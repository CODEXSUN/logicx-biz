"""Server side of logicx-front's Employees page (/audit/employees).

For each active Employee with a User, what they did in a date range: how many
Enquiries (`jobs`), Job Tasks (`tasks`) and Duties (`duties`) they touched, and
how many Sales Invoices they made (`sales`).

They touched a job when they posted a Job Activity on it: a comment, a check-in
or check-out, a photo or document, a location, an estimate or a sub task.
add_job_activity inserts it as the user logged in, so its owner is who posted
it and its creation when, in Frappe's System Settings time zone. Assign To and
Status Change post none, so they don't count. A Duty Reporting counts for its
Duty, the SOP and Employee it is of: once, however many of its periods were
touched (logicx-front's choice).

Their Sales Invoices are those whose Sales Team's first row is a Sales Person
whose Employee they are, counted as sales_view counts the Sales report's bills:
the submitted ones, returns included; drafts and cancelled ones don't.

Employees, Job Activity and Sales Invoices go through `frappe.get_list`, so with
the user's permissions: PermissionError when they may not read one of them at
all, and the records their User Permissions hide are left out. The Duty
Reportings of the Job Activity get_list let them see, and which Employee each
Sales Person is, are read with `get_all`.

`deactivate_employee` serves the page's Deactivate: it sets an Employee's
Status to Inactive and disables its User, with the user's own permissions.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

from logicx_biz.logicx_erp.sales_view import _filters as _sales_filters
from logicx_biz.logicx_hr.duty_view import DUTY_REPORTING_JOB_TYPE
from logicx_biz.logicx_hr.mobile_dashboard import ENQUIRY_JOB_TYPE, ROW_LIMIT
from logicx_biz.logicx_hr.task_view import JOB_TASK


@frappe.whitelist()
def get_employee_stats(from_date: str | None = None, to_date: str | None = None) -> dict:
	"""What each active Employee with a User did from `from_date` to `to_date`,
	inclusive. Without one of them, the range has no bound on that side;
	without both, every date's.

	`rows` holds each Employee's `employee` (its ID), `employee_name`, `me`
	(whether its User is the one logged in), `sales_persons` (the Sales Persons
	whose Employee they are, A to Z), `jobs`, `tasks` and `duties` (how many
	Enquiries, Job Tasks and Duties they touched) and `sales` (how many Sales
	Invoices they made), by name, at most ROW_LIMIT, with `more`.
	"""
	# getdate(None) would be today
	from_date = getdate(from_date) if from_date else None
	to_date = getdate(to_date) if to_date else None

	employees = frappe.get_list(
		"Employee",
		fields=["name", "employee_name", "user_id"],
		filters=[["status", "=", "Active"], ["user_id", "is", "set"]],
		order_by="employee_name asc",
		limit=ROW_LIMIT + 1,
	)
	more = len(employees) > ROW_LIMIT
	employees = employees[:ROW_LIMIT]
	touched = _touched_by_user(from_date, to_date)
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
				"sales": sum(_sales(from_date, to_date, name) for name in own_sales_persons),
			}
		)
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
	in their Sales Team, returns included, as the Sales report counts bills."""
	rows = frappe.get_list(
		"Sales Invoice",
		# aggregates as dicts: this frappe rejects "count(*)" as a string
		fields=[{"COUNT": "*", "as": "bills"}],
		filters=_sales_filters(from_date, to_date, sales_person),
	)
	return cint(rows[0].bills) if rows else 0
