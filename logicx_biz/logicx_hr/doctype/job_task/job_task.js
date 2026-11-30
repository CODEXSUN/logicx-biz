frappe.ui.form.on("Job Task", {

	onload(frm) {
		set_current_employee(frm);
	},

	refresh(frm) {
		set_current_employee(frm);
	},

});

// a new Job Task shows its Lead By, the user's Employee, before it is saved, as an
// Enquiry does (enquiry.js); JobTask.before_validate fills it in on save either way
async function set_current_employee(frm) {
	if (!frm.is_new() || frm.doc.user_employee) {
		return;
	}
	//
	const current_employee = await frappe.xcall("logicx_biz.logicx_hr.doctype.enquiry.enquiry.get_current_employee");
	if (current_employee?.name) {
		frm.set_value("user_employee", current_employee.name);
		frappe.utils.add_link_title("Employee", current_employee.name, current_employee.employee_name);
		await frm.fields_dict.user_employee.set_link_title(current_employee.name);
	}
}
