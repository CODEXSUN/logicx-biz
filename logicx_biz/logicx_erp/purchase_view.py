"""Server side of logicx-front's Purchase report (/audit/purchase, /audit/purchase-invoices).

The report sums the submitted Purchase Invoices by fiscal year, then by month
of one fiscal year, then by date of one month (`get_purchase_summary`), and
lists the invoices of a date range, or of every date (`get_purchase_invoices`),
both by their Supplier Invoice Date (`bill_date`; logicx-front's choice), so
invoices without one are left out. Each can be narrowed to a Supplier, to
the invoices with payment pending, and by their returns (`returns`).
`search_suppliers` serves the page's Supplier filter.

An invoice's value is its Rounded Total, or its Grand Total when rounding is
disabled on it, in the company's currency, as sales_view takes it. Returns
(debit notes: Is Return set) are left out unless `returns` keeps them, and
then count with a negative qty and value; drafts and cancelled invoices don't
count.

Through `frappe.get_list`, so a user sees only what their own permissions
allow: PermissionError when they may not read Purchase Invoices (or
Suppliers) at all, and the records their User Permissions hide are left out.
The fiscal years, months, Payment Pending and `returns` are sales_view's.
"""

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate

from logicx_biz.logicx_erp.sales_view import (
	GROUP_BY,
	ROW_LIMIT,
	_check_returns,
	_fiscal_year_dates,
	_fiscal_year_of,
	_fiscal_years,
	_month_dates,
	_pending_or_filters,
	_returns_filters,
)

# the most suppliers search_suppliers sends (logicx-front's choice)
SUPPLIER_LIMIT = 20

# what `pending` narrows the invoices to: those with payment pending
# (logicx-front's filter)
PENDING = ("payment",)

# the fields read of each invoice, to list it
INVOICE_FIELDS = (
	"name",
	"bill_no",
	"bill_date",
	"supplier",
	"supplier_name",
	"total_qty",
	"base_rounded_total",
	"base_grand_total",
	"remarks",
)

# newest first, to list the newest: by Supplier Invoice Date, then as posted
NEWEST_FIRST = "bill_date desc, posting_date desc, posting_time desc, name desc"


def _filters(from_date=None, to_date=None, supplier=None, returns="include") -> list:
	"""get_list filters for the submitted Purchase Invoices the report covers:
	those with a Supplier Invoice Date, from `from_date` to `to_date`, with
	their returns as `returns` says (sales_view's _returns_filters). A fresh
	list each time: get_list may rework the list it is given in place."""
	filters = [["docstatus", "=", 1], ["bill_date", "is", "set"], *_returns_filters(returns)]
	if from_date:
		filters.append(["bill_date", ">=", str(from_date)])
	if to_date:
		filters.append(["bill_date", "<=", str(to_date)])
	if supplier:
		filters.append(["supplier", "=", supplier])
	return filters


def _check_pending(pending: str | None):
	"""ValidationError unless `pending` is one of PENDING, or none."""
	if pending and pending not in PENDING:
		frappe.throw(_("Unknown pending: {0}").format(escape_html(pending)))


def _sum_by_date(from_date, to_date, supplier, pending=None, returns="include") -> dict:
	"""{Supplier Invoice Date: {bills, total_qty, total_value}}, oldest first:
	one GROUP BY, read in full, as a date range has a row per date at most.
	`pending` and `returns` narrow them as get_purchase_invoices's do."""
	filter_args = (from_date, to_date, supplier, returns)
	totals = {}
	for row in frappe.get_list(
		"Purchase Invoice",
		# aggregates as dicts: this frappe rejects "sum(total_qty)" as a string
		fields=[
			"bill_date",
			{"COUNT": "*", "as": "bills"},
			{"SUM": "total_qty", "as": "total_qty"},
			{"SUM": "base_rounded_total", "as": "total_value"},
		],
		filters=_filters(*filter_args),
		or_filters=_pending_or_filters(pending),
		group_by="bill_date",
		order_by="bill_date asc",
	):
		totals[getdate(row.bill_date)] = {
			"bills": cint(row.bills),
			"total_qty": flt(row.total_qty),
			"total_value": flt(row.total_value),
		}

	# an invoice with rounding disabled has a Rounded Total of 0: its Grand
	# Total is what it was billed for
	for row in frappe.get_list(
		"Purchase Invoice",
		fields=["bill_date", {"SUM": "base_grand_total", "as": "total_value"}],
		filters=[
			*_filters(*filter_args),
			["base_rounded_total", "=", 0],
		],
		or_filters=_pending_or_filters(pending),
		group_by="bill_date",
	):
		day = totals.get(getdate(row.bill_date))
		if day:
			day["total_value"] += flt(row.total_value)
	return totals


@frappe.whitelist()
def get_purchase_summary(
	group_by: str,
	fiscal_year: str | None = None,
	month: str | None = None,
	supplier: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Purchase Invoices summed by period of their Supplier
	Invoice Date, oldest first, as sales_view.get_sales_summary sums the Sales
	Invoices: `group_by` "fiscal_year", "month" (of `fiscal_year`) or "date"
	(of `month`), the current one without them. `supplier`, `pending` and
	`returns` narrow the invoices as get_purchase_invoices's do.

	The same `rows` (`period`, `bills`, `total_qty`, `total_value`),
	`fiscal_year` and `month` as get_sales_summary sends.
	"""
	if group_by not in GROUP_BY:
		frappe.throw(_("Unknown group_by: {0}").format(escape_html(group_by)))
	_check_pending(pending)
	_check_returns(returns)

	fiscal_years = _fiscal_years()
	from_date = to_date = None
	if group_by == "fiscal_year":
		fiscal_year = month = None
	elif group_by == "month":
		# getdate() is Frappe's today
		fiscal_year = fiscal_year or _fiscal_year_of(getdate(), fiscal_years)
		month = None
		from_date, to_date = _fiscal_year_dates(fiscal_year, fiscal_years)
	else:
		month = month or getdate().strftime("%Y-%m")
		from_date, to_date = _month_dates(month)
		fiscal_year = _fiscal_year_of(from_date, fiscal_years)

	rows = {}
	for day, totals in _sum_by_date(from_date, to_date, supplier, pending, returns).items():
		if group_by == "fiscal_year":
			period = _fiscal_year_of(day, fiscal_years)
		elif group_by == "month":
			period = day.strftime("%Y-%m")
		else:
			period = str(day)
		row = rows.setdefault(period, {"period": period, "bills": 0, "total_qty": 0.0, "total_value": 0.0})
		row["bills"] += totals["bills"]
		row["total_qty"] += totals["total_qty"]
		row["total_value"] += totals["total_value"]
	# dates come oldest first, so each period is first met in that order too
	return {"rows": list(rows.values()), "fiscal_year": fiscal_year, "month": month}


@frappe.whitelist()
def get_purchase_invoices(
	from_date: str | None = None,
	to_date: str | None = None,
	supplier: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Purchase Invoices whose Supplier Invoice Date is from
	`from_date` to `to_date`, inclusive, by that date, then as posted. Without
	one of them, the range has no bound on that side; without both, every
	date's (still only those with a Supplier Invoice Date).

	`pending` "payment" narrows them to those with payment pending, as
	sales_view's Payment Pending: an Outstanding Amount that isn't 0 in whole
	rupees; without it, all of them. `returns` (sales_view's RETURNS)
	"exclude", the default, leaves the returns (debit notes) out, "include"
	keeps them, and "only" keeps them alone.

	`rows` holds each invoice's `name`, `bill_no` (Supplier Invoice No),
	`bill_date`, `supplier`, `supplier_name`, `total_qty`, `value` and
	`remarks`. `more` says the rows were cut at ROW_LIMIT: the newest ROW_LIMIT
	are sent, still oldest first (logicx-front's choice).
	"""
	_check_pending(pending)
	_check_returns(returns)

	# getdate(None) would be today
	from_date = getdate(from_date) if from_date else None
	to_date = getdate(to_date) if to_date else None

	invoices = frappe.get_list(
		"Purchase Invoice",
		fields=list(INVOICE_FIELDS),
		filters=_filters(from_date, to_date, supplier, returns),
		or_filters=_pending_or_filters(pending),
		order_by=NEWEST_FIRST,
		limit=ROW_LIMIT + 1,
	)
	more = len(invoices) > ROW_LIMIT
	invoices = invoices[:ROW_LIMIT]
	# listed oldest first
	invoices.reverse()

	return {
		"rows": [
			{
				"name": invoice.name,
				"bill_no": invoice.bill_no,
				"bill_date": str(invoice.bill_date),
				"supplier": invoice.supplier,
				"supplier_name": invoice.supplier_name,
				"total_qty": flt(invoice.total_qty),
				"value": flt(invoice.base_rounded_total) or flt(invoice.base_grand_total),
				"remarks": invoice.remarks,
			}
			for invoice in invoices
		],
		"more": more,
	}


@frappe.whitelist()
def search_suppliers(txt: str) -> dict:
	"""Suppliers whose ID or name contains `txt`, by name, at most
	SUPPLIER_LIMIT, disabled ones too (they have past purchases). `rows` holds
	each one's `name` (its ID) and `supplier_name`."""
	txt = (txt or "").strip()
	if not txt:
		return {"rows": []}
	pattern = f"%{txt}%"
	return {
		"rows": frappe.get_list(
			"Supplier",
			fields=["name", "supplier_name"],
			or_filters=[["name", "like", pattern], ["supplier_name", "like", pattern]],
			order_by="supplier_name asc",
			limit=SUPPLIER_LIMIT,
		)
	}
