"""Server side of logicx-front's Task pages: its Task Jobs and Task Leads lists
(and the CRM dashboard's counts of them), and the Task page (/crm/task/<T#>).

A Job Task (doctype/job_task) has an Enquiry's fields, so these answer as
enquiry_view's get_enquiry_list and get_enquiry do, through the same helpers:

- `get_task_list` lists the logged-in user's open Job Tasks: "jobs", the ones
  assigned to their Employee, or "leads", the ones it created;
- `get_task` reads one Job Task, the activity posted on it, and who is checked
  in on it. Its Mobile is optional, so it may have none.

The Task page's Assign To and Status Change dialogs offer what an Enquiry's do
(enquiry_view.get_assignable_employees, the Enquiry Groups and Statuses), as a
Job Task's List in and Status are an Enquiry Group and an Enquiry Status. The
page posts its comments as Job Comments, and checks in and out with Job
Execution, over REST, against Job Type "Job Task".

Job Tasks are read in one query with their Enquiry Status and Job Summary
(enquiry_view._enquiries), which applies none of the user's permissions:
get_task_list checks that they may read Job Tasks at all, and get_task that they
may read its Job Task, so one they may not read is one that is not there. The
activity and the Job Executions go through `frappe.get_list`, so a user sees
only what their own permissions allow.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import IfNull
from frappe.utils import escape_html

from logicx_biz.logicx_hr.doctype.enquiry.enquiry import get_current_employee
from logicx_biz.logicx_hr.enquiry_view import _activity, _enquiries, _running_executions
from logicx_biz.logicx_hr.member_dashboard import (
	CLOSED_GROUP,
	ENQUIRY_FIELDS,
	TAB_FIELDS,
	_current_employee,
	_enquiry_view,
)
from logicx_biz.logicx_hr.mobile_dashboard import ROW_LIMIT, _multiline_text, _tab

# the DocType, and the Job Type named after it that its jobs' rows are against
JOB_TASK = "Job Task"

# what the lists read of a Job Task: what an Enquiry's are read for, as it has
# the same fields
TASK_FIELDS = ENQUIRY_FIELDS

# what the page reads of the Job Task: what the lists read, and the Task
# Details its card leaves out
TASK_VIEW_FIELDS = (*TASK_FIELDS, "task_details")


@frappe.whitelist()
def get_task_list(tab: str) -> dict:
	"""The logged-in user's Employee, and its open Job Tasks on `tab`: "jobs",
	the ones assigned to it, or "leads", the ones it created.

	Answers as enquiry_view.get_enquiry_list does: `employee` is None, and
	nothing else is read, when no Employee is linked to the user. Otherwise
	`rows` holds the Job Tasks, newest first, without the closed ones (a Status
	in the Closed group), each with its Customer and both Employees by name, its
	Status Group and its Job Summary's counts; and `more` says they were cut at
	ROW_LIMIT.

	The rows are read without the user's permissions on each Job Task: one who
	may read Job Tasks at all sees every one their Employee is on. PermissionError
	when they may not.
	"""
	if tab not in TAB_FIELDS:
		frappe.throw(_("Unknown tab: {0}").format(escape_html(tab)))

	employee = _current_employee()
	if not employee:
		return {"employee": None}
	frappe.has_permission(JOB_TASK, throw=True)

	rows = _enquiries(
		TASK_FIELDS,
		lambda task, status: (task[TAB_FIELDS[tab]] == employee.name)
		# a Job Task with no Status, or one in no group, is open
		& (IfNull(status.status_group, "") != CLOSED_GROUP),
		ROW_LIMIT + 1,
		JOB_TASK,
	)
	return {
		"employee": employee.name,
		"employee_name": employee.employee_name or employee.name,
		**_tab(_enquiry_view(rows)),
	}


@frappe.whitelist()
def get_task(name: str) -> dict:
	"""The Job Task `name`, the activity posted on it, and its Running Job
	Executions.

	Answers as enquiry_view.get_enquiry does, with the Job Task as `task`, as
	get_task_list's rows have it, with its Task Details as `details`: plain
	text, a line per line written. `activity`, `execution`, `others` and
	`employee` are as get_enquiry has them.

	DoesNotExistError when there is no such Job Task, or the user may not read
	it.
	"""
	rows = _enquiries(TASK_VIEW_FIELDS, lambda task, status: task.name == name, 1, JOB_TASK)
	# _enquiries applies no permissions, so the user's on this Job Task are
	# checked here, as get_list would have
	if not rows or not frappe.has_permission(JOB_TASK, doc=rows[0].name):
		frappe.throw(_("Task {0} not found").format(escape_html(name)), frappe.DoesNotExistError)

	task = _enquiry_view(rows)[0]
	task.details = _multiline_text(task.pop("task_details", None))
	employee = get_current_employee()
	execution, others = _running_executions(JOB_TASK, task.name, employee)
	return {
		"employee": employee.name if employee else None,
		"task": task,
		"activity": _tab(_activity(JOB_TASK, task.name)),
		"execution": execution,
		"others": _tab(others),
	}
