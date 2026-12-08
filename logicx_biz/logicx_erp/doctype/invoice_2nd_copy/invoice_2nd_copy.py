"""Invoice 2nd Copy: an invoice's date, number and value as its second (paper)
copy shows them, checked against the Sales Invoice of that number when it is
entered. logicx-front's Invoice 2nd Copy page (/audit/invoice-2nd-copy) lists a
date's entries and adds them through REST v2.

On insert, the number gets the Sales Invoice prefix when it lacks it (padded
with zeros to the naming rule's Digits when it is all digits), the Sales
Invoice of that number is linked, and the three Match checks say whether one
was found and whether its date and value are the copy's. Only on insert (the
user's design), so later edits don't recheck them.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate


class Invoice2ndCopy(Document):
	def before_insert(self):
		self.invoice_number = _full_invoice_number(self.invoice_number)
		invoice = _sales_invoice(self.invoice_number)
		self.sales_invoice = invoice.name if invoice else None
		self.invoice_number_match = 1 if invoice else 0
		# getdate(None) would be today
		self.invoice_date_match = (
			1 if invoice and self.invoice_date and getdate(self.invoice_date) == getdate(invoice.posting_date) else 0
		)
		precision = self.precision("invoice_value")
		self.invoice_value_match = (
			1 if invoice and flt(self.invoice_value, precision) == flt(invoice.value, precision) else 0
		)


def _sales_invoice_naming_rule():
	"""The prefix and digits of the enabled Document Naming Rule for Sales
	Invoices that aren't returns (a condition is_return = 0), the one of
	highest priority, as Frappe tries the rules; None without one. get_all:
	the rules are no secret."""
	rules = frappe.get_all(
		"Document Naming Rule",
		fields=["prefix", "prefix_digits"],
		# filters on the child table share one join, so all three hold for the
		# same condition row
		filters=[
			["document_type", "=", "Sales Invoice"],
			["disabled", "=", 0],
			["Document Naming Rule Condition", "field", "=", "is_return"],
			["Document Naming Rule Condition", "condition", "=", "="],
			["Document Naming Rule Condition", "value", "=", "0"],
		],
		order_by="priority desc",
		limit=1,
	)
	return rules[0] if rules else None


def _full_invoice_number(number: str | None) -> str:
	"""`number` with the Sales Invoice prefix when it doesn't start with it:
	"123" is "INV-00123" for prefix "INV-" and 5 digits. Only a number of
	digits alone is padded (the user's choice); anything else is prefixed as
	it is. As it is without a naming rule."""
	number = (number or "").strip()
	if not number:
		return number
	rule = _sales_invoice_naming_rule()
	if not rule or not rule.prefix or number.startswith(rule.prefix):
		return number
	if number.isascii() and number.isdigit():
		number = number.zfill(cint(rule.prefix_digits))
	return rule.prefix + number


def _sales_invoice(name: str):
	"""The submitted Sales Invoice named `name`, with its `posting_date` and
	`value`: its Rounded Total, or its Grand Total when rounding is disabled on
	it, in the company's currency, as logicx-front's Sales pages count it (the
	user's choice). None for a draft or cancelled one, or none at all.
	get_all, as Frappe checks a Link: the entry says only whether they match."""
	invoices = frappe.get_all(
		"Sales Invoice",
		fields=["name", "posting_date", "base_rounded_total", "base_grand_total"],
		filters={"name": name, "docstatus": 1},
		limit=1,
	)
	if not invoices:
		return None
	invoice = invoices[0]
	invoice.value = flt(invoice.base_rounded_total) or flt(invoice.base_grand_total)
	return invoice
