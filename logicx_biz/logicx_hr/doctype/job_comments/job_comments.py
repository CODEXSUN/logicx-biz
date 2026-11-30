import frappe
from frappe import _
from frappe.model.document import Document

from logicx_biz.logicx_hr.doctype.job_activity.job_activity import add_job_activity
from logicx_biz.logicx_hr.doctype.job_summary.job_summary import update_job_summary

TRIGGER_FIELDS = ("job_type", "job_id", "comment")
# the fields its count in Job Summary goes by
SUMMARY_FIELDS = ("job_type", "job_id")
# the Job Types whose record has a Mobile, which a comment on it takes (a Job Type is
# named after its DocType). A Job Task's is optional, so its comment may have none.
MOBILE_JOB_TYPES = ("Enquiry", "Job Task")


class JobComments(Document):
	def validate(self):
		self.set_mobile()
		self.validate_job_or_mobile()

	def set_mobile(self):
		"""Mobile is the Enquiry's (or the Job Task's) Mobile; other Job Types have none. A
		comment on no job is on the Mobile it was given, which is kept.

		Job ID is a Dynamic Link, which fetch_from cannot follow, so it is fetched here.
		"""
		if self.job_type in MOBILE_JOB_TYPES and self.job_id:
			self.mobile = frappe.db.get_value(self.job_type, self.job_id, "mobile")
		elif self.job_type or self.job_id:
			self.mobile = None

	def validate_job_or_mobile(self):
		"""A comment is on a job -- Job Type and Job ID both -- or, with neither, on a Mobile.

		Which is why none of the three is reqd in the DocType; the form marks whichever
		is needed (see job_comments.js).
		"""
		if not (self.job_type or self.job_id):
			if not self.mobile:
				frappe.throw(_("Either Mobile, or Job Type and Job ID, is required"))
			return

		if not (self.job_type and self.job_id):
			frappe.throw(_("Job Type and Job ID are both required for a comment on a job"))

	def on_update(self):
		if any(self.has_value_changed(fieldname) for fieldname in TRIGGER_FIELDS):
			self.post_job_activity()
		if any(self.has_value_changed(fieldname) for fieldname in SUMMARY_FIELDS):
			update_job_summary(self)

	def after_delete(self):
		update_job_summary(self)

	def post_job_activity(self):
		# a comment on a Mobile alone has no job, and so no timeline to post to
		add_job_activity(self.job_type, self.job_id, self.comment, self.doctype, self.name)
