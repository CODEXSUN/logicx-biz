from frappe.model.document import Document

from logicx_biz.logicx_hr.doctype.enquiry.enquiry import get_current_employee


class JobTask(Document):
	def before_validate(self):
		# Lead By is the Employee who created the Job Task, as on an Enquiry
		# (Enquiry.before_validate): required, and read-only on the form
		if self.user_employee:
			return
		#
		employee_doc = get_current_employee()
		self.user_employee = employee_doc.name if employee_doc else None
