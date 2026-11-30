"""Replace the "Task" default Job Type with "Job Task".

"Job Task", logicx_biz's own task (logicx_hr/doctype/job_task), takes "Task"'s place as a default
Job Type, at the same idx in the picker. "Task" is ERPNext's Projects Task.

Rows already against "Task" have an ERPNext Task as their Job ID, not a Job Task, so they can't
move over. With none, the "Task" Job Type is deleted. Otherwise it is kept, out of the picker, so
those rows still point at their Task; the patch prints how many there are.

A site with no "Task" Job Type, as on a fresh install, gets "Job Task" from create_job_types. Runs
after the model sync, which creates the Job Task DocType that the Job Type links to.
"""

import frappe

from logicx_biz.patches.create_job_types import create_job_type
from logicx_biz.patches.replace_duty_job_type_with_duty_reporting import JOB_DOCTYPES


def execute():
	if not frappe.db.exists("Job Type", "Task"):
		return

	idx = frappe.db.get_value("Job Type", "Task", "idx")
	job_rows = sum(frappe.db.count(doctype, {"job_type": "Task"}) for doctype in JOB_DOCTYPES)
	if job_rows:
		print(f"Job Type: kept Task for {job_rows} rows against a Task")
	else:
		frappe.delete_doc("Job Type", "Task", ignore_permissions=True, force=True)
		print("Job Type: deleted Task, no rows against it")
	create_job_type("Job Task", idx=idx)
