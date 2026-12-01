import frappe
from frappe import _
from frappe.model.document import Document

from logicx_biz.logicx_hr.doctype.enquiry.enquiry import get_current_employee
from logicx_biz.logicx_hr.doctype.job_activity.job_activity import add_job_activity

# a Job Task under a job -- Job Type + Job ID, both optional -- is that job's Sub Task, and
# posts a line to its Job Activity when it is put under it
TRIGGER_FIELDS = ("job_type", "job_id")
MESSAGE_TEMPLATE = "Sub Task {name}: {title}"


class JobTask(Document):
	def before_validate(self):
		# Lead By is the Employee who created the Job Task, as on an Enquiry
		# (Enquiry.before_validate): required, and read-only on the form
		if self.user_employee:
			return
		#
		employee_doc = get_current_employee()
		self.user_employee = employee_doc.name if employee_doc else None

	def validate(self):
		self.validate_job()

	def validate_job(self):
		"""A Job Task stands alone, or is under a job: Job Type and Job ID both, or neither.
		It can't be under itself.
		"""
		if bool(self.job_type) != bool(self.job_id):
			frappe.throw(_("Job Type and Job ID are both required for a Sub Task, or neither"))
		if self.job_type == self.doctype and self.job_id == self.name:
			frappe.throw(_("A Job Task can't be a Sub Task of itself"))

	def on_update(self):
		# on insert too, when every field counts as changed
		if any(self.has_value_changed(fieldname) for fieldname in TRIGGER_FIELDS):
			self.post_job_activity()

	def post_job_activity(self):
		# a Job Task under no job has no timeline to post to: add_job_activity posts nothing
		activity_details = MESSAGE_TEMPLATE.format(name=self.name, title=self.title)
		add_job_activity(self.job_type, self.job_id, activity_details, self.doctype, self.name)
