"""Server side of logicx-front's Delivery Note report (/audit/delivery-note, /audit/delivery-note-vouchers).

The report sums the submitted Delivery Notes (DCs) by fiscal year, then by
month of one fiscal year, then by date of one month
(`get_delivery_note_summary`), and lists the delivery notes of a date range,
or of every date (`get_delivery_notes`), both by their Posting Date. Each can
be narrowed to a Customer, to the delivery notes with billing pending, and by
their returns (`returns`). The page's Customer filter is sales_view's
`search_customers`.

A delivery note's value is its Rounded Total, or its Grand Total when
rounding is disabled on it, in the company's currency, as sales_view takes an
invoice's. Returns (Is Return set) are left out unless `returns` keeps them,
and then count with a negative qty and value; drafts and cancelled delivery
notes don't count.

Through `frappe.get_list`, so a user sees only what their own permissions
allow: PermissionError when they may not read Delivery Notes at all, and the
records their User Permissions hide are left out. The fiscal years, months
and `returns` are sales_view's, and Billing Pending is
purchase_receipt_view's rule (the user's choice).
"""

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate

from logicx_biz.logicx_erp.purchase_receipt_view import _check_pending
from logicx_biz.logicx_erp.sales_view import (
	GROUP_BY,
	NEWEST_FIRST,
	ROW_LIMIT,
	_check_returns,
	_fiscal_year_dates,
	_fiscal_year_of,
	_fiscal_years,
	_month_dates,
	_returns_filters,
)

# the fields read of each delivery note, to list it
DELIVERY_NOTE_FIELDS = (
	"name",
	"posting_date",
	"customer",
	"customer_name",
	"total_qty",
	"base_rounded_total",
	"base_grand_total",
	"instructions",
)


def _filters(from_date=None, to_date=None, customer=None, pending=None, returns="include") -> list:
	"""get_list filters for the submitted Delivery Notes the report covers,
	from `from_date` to `to_date`, with their returns as `returns` says
	(sales_view's _returns_filters). `pending` "unbilled" keeps those with
	billing pending: a % Amount Billed under 100, as ERPNext's To Bill status
	takes it, but not Closed ones, nor Return Issued ones (those returned in
	full), so returns (Return) not yet billed too, where `returns` keeps them
	(the user's choice, as for Purchase Receipts). A fresh list each time:
	get_list may rework the list it is given in place."""
	filters = [["docstatus", "=", 1], *_returns_filters(returns)]
	if from_date:
		filters.append(["posting_date", ">=", str(from_date)])
	if to_date:
		filters.append(["posting_date", "<=", str(to_date)])
	if customer:
		filters.append(["customer", "=", customer])
	if pending == "unbilled":
		filters.append(["per_billed", "<", 100])
		filters.append(["status", "not in", ["Closed", "Return Issued"]])
	return filters


def _sum_by_date(from_date, to_date, customer, pending=None, returns="include") -> dict:
	"""{Posting Date: {bills, total_qty, total_value}}, oldest first: one GROUP
	BY, read in full, as a date range has a row per date at most."""
	filter_args = (from_date, to_date, customer, pending, returns)
	totals = {}
	for row in frappe.get_list(
		"Delivery Note",
		# aggregates as dicts: this frappe rejects "sum(total_qty)" as a string
		fields=[
			"posting_date",
			{"COUNT": "*", "as": "bills"},
			{"SUM": "total_qty", "as": "total_qty"},
			{"SUM": "base_rounded_total", "as": "total_value"},
		],
		filters=_filters(*filter_args),
		group_by="posting_date",
		order_by="posting_date asc",
	):
		totals[getdate(row.posting_date)] = {
			"bills": cint(row.bills),
			"total_qty": flt(row.total_qty),
			"total_value": flt(row.total_value),
		}

	# a delivery note with rounding disabled has a Rounded Total of 0: its
	# Grand Total is its value
	for row in frappe.get_list(
		"Delivery Note",
		fields=["posting_date", {"SUM": "base_grand_total", "as": "total_value"}],
		filters=[
			*_filters(*filter_args),
			["base_rounded_total", "=", 0],
		],
		group_by="posting_date",
	):
		day = totals.get(getdate(row.posting_date))
		if day:
			day["total_value"] += flt(row.total_value)
	return totals


@frappe.whitelist()
def get_delivery_note_summary(
	group_by: str,
	fiscal_year: str | None = None,
	month: str | None = None,
	customer: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Delivery Notes summed by period of their Posting Date,
	oldest first, as sales_view.get_sales_summary sums the Sales Invoices:
	`group_by` "fiscal_year", "month" (of `fiscal_year`) or "date" (of
	`month`), the current one without them. `customer`, `pending` and
	`returns` narrow the delivery notes as get_delivery_notes's do.

	The same `rows` (`period`, `bills`, `total_qty`, `total_value`),
	`fiscal_year` and `month` as get_sales_summary sends; `bills` counts the
	delivery notes.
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
	for day, totals in _sum_by_date(from_date, to_date, customer, pending, returns).items():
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
def get_delivery_notes(
	from_date: str | None = None,
	to_date: str | None = None,
	customer: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Delivery Notes whose Posting Date is from `from_date` to
	`to_date`, inclusive, in posting order (by Posting Date, then Posting
	Time, then name). Without one of them, the range has no bound on that
	side; without both, every date's.

	`pending` "unbilled" narrows them to those with billing pending: a %
	Amount Billed under 100, and neither Closed nor Return Issued; without it,
	all of them. `returns` (sales_view's RETURNS) "exclude", the default,
	leaves the returns out, "include" keeps them, and "only" keeps them alone.

	`rows` holds each delivery note's `name`, `posting_date`, `customer`,
	`customer_name`, `total_qty`, `value` and `instructions`. `more` says the
	rows were cut at ROW_LIMIT: the newest ROW_LIMIT are sent, still oldest
	first (logicx-front's choice).
	"""
	_check_pending(pending)
	_check_returns(returns)

	# getdate(None) would be today
	from_date = getdate(from_date) if from_date else None
	to_date = getdate(to_date) if to_date else None

	notes = frappe.get_list(
		"Delivery Note",
		fields=list(DELIVERY_NOTE_FIELDS),
		filters=_filters(from_date, to_date, customer, pending, returns),
		order_by=NEWEST_FIRST,
		limit=ROW_LIMIT + 1,
	)
	more = len(notes) > ROW_LIMIT
	notes = notes[:ROW_LIMIT]
	# listed oldest first
	notes.reverse()

	return {
		"rows": [
			{
				"name": note.name,
				"posting_date": str(note.posting_date),
				"customer": note.customer,
				"customer_name": note.customer_name,
				"total_qty": flt(note.total_qty),
				"value": flt(note.base_rounded_total) or flt(note.base_grand_total),
				"instructions": note.instructions,
			}
			for note in notes
		],
		"more": more,
	}
