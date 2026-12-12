"""Server side of logicx-front's Employees Worked and Employees Assigned pages
(/audit/employees-worked, /audit/employees-assigned).

`get_employee_worked`: for each active Employee with a User, what they did in a
date range: how many Enquiries (`jobs`), Job Tasks (`tasks`) and Duties
(`duties`) they touched, how many hours they checked in for (`hours`), how
many Enquiries (`leads`) and Job Tasks (`task_leads`) they are the Lead By of,
and how many Sales Invoices they made (`sales`).

They touched a job when they posted a Job Activity on it: a comment, a check-in
or check-out, a photo or document, a location, an estimate or a sub task.
add_job_activity inserts it as the user logged in, so its owner is who posted
it and its creation when, in Frappe's System Settings time zone. Assign To and
Status Change post none, so they don't count. A Duty Reporting counts for its
Duty, the SOP and Employee it is of: once, however many of its periods were
touched (logicx-front's choice).

Their hours are the Hours of their Completed Job Executions (check-in to
check-out) whose Date, the day they checked in, is in the range, summed: on
any job, an Enquiry, Job Task, Duty Reporting, Customer or Supplier
(logicx-front's choices). A Running or Cancelled one has none.

Their leads are the Enquiries and Job Tasks whose Lead By (`user_employee`) they
are and whose Date is in the range, whatever their Status, closed ones too
(logicx-front's choices), as Leads and Task Leads list them by Lead By.

Their Sales Invoices are those whose Sales Team's first row is a Sales Person
whose Employee they are, counted as sales_view counts the Sales report's bills
with its returns included (`returns` "include"): the submitted ones, returns
too; drafts and cancelled ones don't.

Employees, Job Activity, Job Executions, Enquiries, Job Tasks and Sales
Invoices go through `frappe.get_list`, so with the user's permissions:
PermissionError when they may not read one of them at all, and the records
their User Permissions hide are left out. The Duty Reportings of the Job Activity get_list let them see,
and which Employee each Sales Person is, are read with `get_all`.

`get_employee_assignments`: for the same Employees, what is assigned to them
now: how many open Enquiries (`jobs`) and Job Tasks (`tasks`) they are the
Assigned To of, open as Jobs and Task Jobs list them (a Status outside the
Closed group), and how many Duties are theirs (`duties`; a Duty has no
Status). Counted through `frappe.get_list` too: PermissionError when the user
may not read Enquiries, Job Tasks or Duties at all.

`deactivate_employee` sets an Employee's Status to Inactive and disables its
User, with the user's own permissions. `set_employee_status` serves the
Employee page's Change Status (/audit/employee/<id>): any Status, with the
User enabled for Active and disabled for the rest.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from logicx_biz.logicx_erp.sales_view import _filters as _sales_filters
from logicx_biz.logicx_hr.duty_view import DUTY_REPORTING_JOB_TYPE
from logicx_biz.logicx_hr.member_dashboard import _closed_statuses
from logicx_biz.logicx_hr.mobile_dashboard import ENQUIRY_JOB_TYPE
from logicx_biz.logicx_hr.task_view import JOB_TASK

# the most Employees get_employee_worked and get_employee_assignments send
# (logicx-front's choice)
EMPLOYEE_LIMIT = 1000


@frappe.whitelist()
def get_employee_worked(from_date: str | None = None, to_date: str | None = None) -> dict:
	"""What each active Employee with a User did from `from_date` to `to_date`,
	inclusive. Without one of them, the range has no bound on that side;
	without both, every date's.

	`rows` holds each Employee's `employee` (its ID), `employee_name`, `me`
	(whether its User is the one logged in), `sales_persons` (the Sales Persons
	whose Employee they are, A to Z), `jobs`, `tasks` and `duties` (how many
	Enquiries, Job Tasks and Duties they touched), `hours` (their Completed Job
	Executions' Hours, summed, unrounded), `leads` and `task_leads` (how many
	Enquiries and Job Tasks dated in the range they are the Lead By of, any
	Status) and `sales` (how many Sales Invoices they made), by name, at most
	EMPLOYEE_LIMIT, with `more`.
	"""
	# getdate(None) would be today
	from_date = getdate(from_date) if from_date else None
	to_date = getdate(to_date) if to_date else None

	employees, more = _active_employees()
	touched = _touched_by_user(from_date, to_date)
	hours = _hours(from_date, to_date)
	leads = _count_by(ENQUIRY_JOB_TYPE, "user_employee", from_date=from_date, to_date=to_date)
	task_leads = _count_by(JOB_TASK, "user_employee", from_date=from_date, to_date=to_date)
	sales_persons = _sales_persons([employee.name for employee in employees])

	rows = []
	for employee in employees:
		jobs = touched.get(employee.user_id, {})
		own_sales_persons = sales_persons.get(employee.name, [])
		rows.append(
			{
				"employee": employee.name,
				"employee_name": employee.employee_name,
				"me": employee.user_id == frappe.session.user,
				"sales_persons": own_sales_persons,
				"jobs": len(jobs.get(ENQUIRY_JOB_TYPE, ())),
				"tasks": len(jobs.get(JOB_TASK, ())),
				"duties": len(jobs.get(DUTY_REPORTING_JOB_TYPE, ())),
				"hours": hours.get(employee.name, 0),
				"leads": leads.get(employee.name, 0),
				"task_leads": task_leads.get(employee.name, 0),
				"sales": sum(_sales(from_date, to_date, name) for name in own_sales_persons),
			}
		)
	return {"rows": rows, "more": more}


@frappe.whitelist()
def get_employee_assignments() -> dict:
	"""What is assigned to each active Employee with a User now.

	`rows` holds each Employee's `employee` (its ID), `employee_name`, `me`
	(whether its User is the one logged in), `jobs` and `tasks` (how many open
	Enquiries and Job Tasks they are the Assigned To of: those whose Status
	isn't in the Closed group, as Jobs and Task Jobs list them) and `duties`
	(how many Duties are theirs), by name, at most EMPLOYEE_LIMIT, with `more`.
	"""
	employees, more = _active_employees()
	closed = _closed_statuses()
	jobs = _count_by(ENQUIRY_JOB_TYPE, "assigned_to_employee", closed)
	tasks = _count_by(JOB_TASK, "assigned_to_employee", closed)
	# a Duty has no Status: each one counts
	duties = _count_by("Duty", "employee")

	rows = [
		{
			"employee": employee.name,
			"employee_name": employee.employee_name,
			"me": employee.user_id == frappe.session.user,
			"jobs": jobs.get(employee.name, 0),
			"tasks": tasks.get(employee.name, 0),
			"duties": duties.get(employee.name, 0),
		}
		for employee in employees
	]
	return {"rows": rows, "more": more}


@frappe.whitelist(methods=["POST"])
def deactivate_employee(employee: str) -> dict:
	"""Deactivates the Employee `employee`: sets its Status to Inactive and
	disables its User, so they can't sign in.

	One request, so one transaction: when either save fails, Frappe rolls back
	both. POST only, as Frappe commits only an unsafe method's writes. Each
	save checks the user may write the record (PermissionError), and Frappe
	refuses what it would refuse in the desk, such as disabling the last System
	Manager. The logged-in user's own Employee is refused (logicx-front's
	choice), so no one locks themselves out here. One already Inactive, or a
	User already disabled, is left as it is. Answers with the Employee's
	`employee` (its ID).
	"""
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("write")
	if doc.user_id and doc.user_id == frappe.session.user:
		frappe.throw(_("You can't deactivate yourself."))

	# the Employee first: ERPNext refuses to save an Active Employee whose User
	# is disabled
	if doc.status != "Inactive":
		doc.status = "Inactive"
		doc.save()
	if doc.user_id:
		# read now: saving the Employee may have saved its User too
		user = frappe.get_doc("User", doc.user_id)
		if user.enabled:
			user.enabled = 0
			user.save()
	return {"employee": doc.name}


# the Statuses an Employee can have, as ERPNext's Employee names them
EMPLOYEE_STATUSES = ("Active", "Inactive", "Suspended", "Left")


@frappe.whitelist(methods=["POST"])
def set_employee_status(employee: str, status: str) -> dict:
	"""Sets the Employee `employee`'s Status to `status` (Active, Inactive,
	Suspended or Left), and its User to match: enabled for Active, disabled for
	the rest, so only an Active Employee can sign in (logicx-front's choice).

	One request, so one transaction: when either save fails, Frappe rolls back
	both. POST only, as Frappe commits only an unsafe method's writes. Each
	save checks the user may write the record (PermissionError), and Frappe
	refuses what it would refuse in the desk, such as Left without a Relieving
	Date, or disabling the last System Manager. The logged-in user's own
	Employee is refused (logicx-front's choice), so no one locks themselves out
	here. A Status, or a User, already as asked is left as it is. Answers with
	the Employee's `employee` (its ID) and `status`.
	"""
	if status not in EMPLOYEE_STATUSES:
		frappe.throw(_("Status must be one of {0}.").format(", ".join(EMPLOYEE_STATUSES)))
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("write")
	if doc.user_id and doc.user_id == frappe.session.user:
		frappe.throw(_("You can't change your own status."))

	# ERPNext refuses to save an Active Employee whose User is disabled: so the
	# User is enabled before the Employee turns Active, and disabled after it
	# has left Active
	active = status == "Active"
	if active:
		_set_user_enabled(doc.user_id, True)
	if doc.status != status:
		doc.status = status
		doc.save()
	if not active:
		_set_user_enabled(doc.user_id, False)
	return {"employee": doc.name, "status": doc.status}


def _set_user_enabled(user_id: str | None, enabled: bool) -> None:
	"""Enables or disables the User `user_id`, unless it already is; nothing
	without one. Read now: saving the Employee may have saved its User too."""
	if not user_id:
		return
	user = frappe.get_doc("User", user_id)
	if bool(user.enabled) != enabled:
		user.enabled = 1 if enabled else 0
		user.save()


def _active_employees() -> tuple[list, bool]:
	"""The active Employees with a User, by name, at most EMPLOYEE_LIMIT, each
	with its `name`, `employee_name` and `user_id`; and whether there were
	more."""
	employees = frappe.get_list(
		"Employee",
		fields=["name", "employee_name", "user_id"],
		filters=[["status", "=", "Active"], ["user_id", "is", "set"]],
		order_by="employee_name asc",
		limit=EMPLOYEE_LIMIT + 1,
	)
	return employees[:EMPLOYEE_LIMIT], len(employees) > EMPLOYEE_LIMIT


def _count_by(doctype: str, field: str, closed: list | None = None, from_date=None, to_date=None) -> dict:
	"""{Employee: how many `doctype` records have them in `field`}; with
	`closed`, leaving out those whose Status is one of them; with `from_date`
	or `to_date`, only those whose Date is from one to the other, inclusive.
	get_list, so with the user's permissions: PermissionError when they may not
	read `doctype` at all, and the records their User Permissions hide aren't
	counted."""
	filters = [[field, "is", "set"]]
	# no Status in the group, nothing to leave out
	if closed:
		filters.append(["status", "not in", closed])
	if from_date:
		filters.append(["date", ">=", str(from_date)])
	if to_date:
		filters.append(["date", "<=", str(to_date)])
	rows = frappe.get_list(
		doctype,
		# the aggregate as a dict: this frappe rejects "count(*)" as a string
		fields=[field, {"COUNT": "*", "as": "records"}],
		filters=filters,
		group_by=field,
	)
	return {row[field]: cint(row.records) for row in rows}


def _touched_by_user(from_date, to_date) -> dict:
	"""{user: {Job Type: set of what they touched}}: Enquiries and Job Tasks by
	name, Duties as (SOP, Employee), from the Job Activity they posted in the
	range."""
	filters = [["job_type", "in", [ENQUIRY_JOB_TYPE, JOB_TASK, DUTY_REPORTING_JOB_TYPE]]]
	# creation is a datetime: the range's last day runs up to the next one's start
	if from_date:
		filters.append(["creation", ">=", f"{from_date} 00:00:00"])
	if to_date:
		filters.append(["creation", "<", f"{add_days(to_date, 1)} 00:00:00"])
	activity = frappe.get_list(
		"Job Activity",
		fields=["owner", "job_type", "job_id"],
		filters=filters,
		distinct=True,
	)

	# a Duty Reporting is one period of a Duty: its SOP and Employee. get_all:
	# these are only the ones get_list has already let the user see activity on.
	reporting_ids = {row.job_id for row in activity if row.job_type == DUTY_REPORTING_JOB_TYPE}
	duties = {}
	if reporting_ids:
		duties = {
			row.name: (row.sop, row.employee)
			for row in frappe.get_all(
				"Duty Reporting",
				fields=["name", "sop", "employee"],
				filters={"name": ("in", list(reporting_ids))},
			)
		}

	touched = {}
	for row in activity:
		job = duties.get(row.job_id) if row.job_type == DUTY_REPORTING_JOB_TYPE else row.job_id
		# a Duty Reporting since deleted has no Duty to count for
		if job:
			touched.setdefault(row.owner, {}).setdefault(row.job_type, set()).add(job)
	return touched


def _hours(from_date, to_date) -> dict:
	"""{Employee: the Hours of their Completed Job Executions whose Date is in
	the range, summed}, on any job. get_list, so with the user's permissions:
	PermissionError when they may not read Job Executions at all, and those
	their User Permissions hide aren't counted."""
	filters = [["status", "=", "Completed"]]
	if from_date:
		filters.append(["date", ">=", str(from_date)])
	if to_date:
		filters.append(["date", "<=", str(to_date)])
	rows = frappe.get_list(
		"Job Execution",
		# aggregates as dicts: this frappe rejects "sum(hours)" as a string
		fields=["employee", {"SUM": "hours", "as": "hours"}],
		filters=filters,
		group_by="employee",
	)
	# to Hours' precision, so a sum comes back as 57.5, never 57.4999...
	return {row.employee: flt(row.hours, 2) for row in rows}


def _sales_persons(employees: list) -> dict:
	"""{Employee: the Sales Persons whose Employee they are, A to Z}. get_all:
	who sells as whom is no secret, and the invoices are read with get_list."""
	if not employees:
		return {}
	sales_persons = {}
	for row in frappe.get_all(
		"Sales Person",
		fields=["name", "employee"],
		filters={"employee": ("in", employees)},
		order_by="name asc",
	):
		sales_persons.setdefault(row.employee, []).append(row.name)
	return sales_persons


def _sales(from_date, to_date, sales_person: str) -> int:
	"""How many submitted Sales Invoices in the range have `sales_person` first
	in their Sales Team, returns included, as the Sales report counts bills
	with `returns` "include" (_sales_filters' default)."""
	rows = frappe.get_list(
		"Sales Invoice",
		# aggregates as dicts: this frappe rejects "count(*)" as a string
		fields=[{"COUNT": "*", "as": "bills"}],
		filters=_sales_filters(from_date, to_date, sales_person),
	)
	return cint(rows[0].bills) if rows else 0
