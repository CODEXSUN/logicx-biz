"""Server side of logicx-front's Sales report (/audit/sales, /audit/sales-invoices).

The report sums the submitted Sales Invoices by fiscal year, then by month of
one fiscal year, then by date of one month (`get_sales_summary`), and lists
the invoices of a date range, or of every date (`get_sales_invoices`). Each
can be narrowed to a Customer and to a Sales Person: the first row of an
invoice's Sales Team, as the Daily Sales report reads it; to the invoices
with payment pending, or with their 2nd copy pending (no Invoice 2nd Copy links
them yet); and by their returns (`returns`). `search_customers` serves the
page's Customer filter.

An invoice's value is its Rounded Total, or its Grand Total when rounding is
disabled on it (ERPNext then leaves its Rounded Total at 0), in the company's
currency. Returns (credit notes: Is Return set) are left out unless `returns`
keeps them, and then count with a negative qty and value; drafts and
cancelled invoices don't count.

Through `frappe.get_list`, so a user sees only what their own permissions
allow: PermissionError when they may not read Sales Invoices (or Customers, or
Invoice 2nd Copies for the 2nd copies pending) at all, and the records their
User Permissions hide are left out.
"""

import datetime
import re
from itertools import islice

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, get_last_day, getdate

# what get_sales_summary groups by
GROUP_BY = ("fiscal_year", "month", "date")

# the most invoices get_sales_invoices lists (logicx-front's choice). one more
# is read, so the page can tell a list cut short here from one that holds
# exactly this many.
ROW_LIMIT = 500

# the most customers search_customers sends (logicx-front's choice)
CUSTOMER_LIMIT = 20

# what `pending` narrows the invoices to: those with payment pending, or with
# their 2nd copy pending (logicx-front's filter)
PENDING = ("payment", "2nd_copy")

# what `returns` does with the returns (Is Return set: credit notes, debit
# notes, DC and GRN returns): leave them out, the default; keep them too; or
# keep them alone (logicx-front's filter)
RETURNS = ("exclude", "include", "only")

# how many invoices are read at a time while looking for the ones no Invoice
# 2nd Copy links
COPY_SCAN_PAGE = 1000

# the fields read of each invoice, to list it or, for the 2nd copies pending,
# to sum it
INVOICE_FIELDS = (
	"name",
	"posting_date",
	"customer",
	"customer_name",
	"total_qty",
	"base_rounded_total",
	"base_grand_total",
)

# the orders invoices are read in: newest first, to list the newest; oldest
# first, to sum them by date
NEWEST_FIRST = "posting_date desc, posting_time desc, name desc"
OLDEST_FIRST = "posting_date asc, posting_time asc, name asc"


def _returns_filters(returns: str) -> list:
	"""get_list filters for `returns` (one of RETURNS), on a doctype with Is
	Return (`is_return`): "exclude" leaves the returns out, "only" keeps them
	alone, and "include" keeps them with the rest."""
	if returns == "include":
		return []
	return [["is_return", "=", 1 if returns == "only" else 0]]


def _check_returns(returns: str):
	"""ValidationError unless `returns` is one of RETURNS."""
	if returns not in RETURNS:
		frappe.throw(_("Unknown returns: {0}").format(escape_html(returns or "")))


def _filters(from_date=None, to_date=None, sales_person=None, customer=None, returns="include") -> list:
	"""get_list filters for the submitted Sales Invoices the report covers,
	with their returns as `returns` says (_returns_filters). A fresh list each
	time: get_list may rework the list it is given in place."""
	filters = [["docstatus", "=", 1], *_returns_filters(returns)]
	if from_date:
		filters.append(["posting_date", ">=", str(from_date)])
	if to_date:
		filters.append(["posting_date", "<=", str(to_date)])
	if customer:
		filters.append(["customer", "=", customer])
	if sales_person:
		# filters on the child table share one join, so both hold for the same
		# row: the Sales Team's first
		filters.append(["Sales Team", "sales_person", "=", sales_person])
		filters.append(["Sales Team", "idx", "=", 1])
	return filters


def _check_pending(pending: str | None):
	"""ValidationError unless `pending` is one of PENDING, or none."""
	if pending and pending not in PENDING:
		frappe.throw(_("Unknown pending: {0}").format(escape_html(pending)))


def _pending_or_filters(pending: str | None) -> list | None:
	"""get_list or_filters for `pending` "payment", the invoices with payment
	pending: those whose Outstanding Amount isn't 0 in whole rupees,
	ROUND(outstanding_amount, 0) as the Daily Sales report's Pending column
	shows it (the user's choice). So partly or fully unpaid invoices, and
	returns whose credit isn't settled yet. ROUND takes halves away from 0.
	None for any other `pending`. A fresh list each time, as _filters."""
	if pending != "payment":
		return None
	return [["outstanding_amount", ">=", 0.5], ["outstanding_amount", "<=", -0.5]]


def _uncopied_invoices(filter_args: tuple, order_by: str):
	"""The invoices `_filters(*filter_args)` picks that no Invoice 2nd Copy's
	Sales Invoice links, in `order_by`'s order, read only as far as they are
	taken.

	get_list can't join the copies to the invoices, so the invoices are read
	COPY_SCAN_PAGE at a time, dropping each page's linked ones. The copies
	through get_list too, so with the user's permissions (the user's choice):
	PermissionError when they may not read Invoice 2nd Copies."""
	start = 0
	while True:
		page = frappe.get_list(
			"Sales Invoice",
			fields=list(INVOICE_FIELDS),
			filters=_filters(*filter_args),
			order_by=order_by,
			limit_start=start,
			limit=COPY_SCAN_PAGE,
		)
		if page:
			copied = set(
				frappe.get_list(
					"Invoice 2nd Copy",
					filters=[["sales_invoice", "in", [invoice.name for invoice in page]]],
					pluck="sales_invoice",
				)
			)
			yield from (invoice for invoice in page if invoice.name not in copied)
		if len(page) < COPY_SCAN_PAGE:
			return
		start += COPY_SCAN_PAGE


def _sum_without_2nd_copy(filter_args: tuple) -> dict:
	"""_sum_by_date's sums, of only the invoices no Invoice 2nd Copy links:
	get_list can't join the copies, so every invoice in the range is read
	(_uncopied_invoices), oldest first, and summed here."""
	totals = {}
	for invoice in _uncopied_invoices(filter_args, OLDEST_FIRST):
		day = totals.setdefault(
			getdate(invoice.posting_date), {"bills": 0, "total_qty": 0.0, "total_value": 0.0}
		)
		day["bills"] += 1
		day["total_qty"] += flt(invoice.total_qty)
		day["total_value"] += flt(invoice.base_rounded_total) or flt(invoice.base_grand_total)
	return totals


def _sum_by_date(from_date, to_date, sales_person, customer, pending=None, returns="include") -> dict:
	"""{posting date: {bills, total_qty, total_value}}, oldest first: one
	GROUP BY, read in full, as a date range has a row per date at most.
	Narrowed by `pending` and `returns` as get_sales_invoices is: for
	"2nd_copy", summed by _sum_without_2nd_copy instead."""
	filter_args = (from_date, to_date, sales_person, customer, returns)
	if pending == "2nd_copy":
		return _sum_without_2nd_copy(filter_args)

	totals = {}
	for row in frappe.get_list(
		"Sales Invoice",
		# aggregates as dicts: this frappe rejects "sum(total_qty)" as a string
		fields=[
			"posting_date",
			{"COUNT": "*", "as": "bills"},
			{"SUM": "total_qty", "as": "total_qty"},
			{"SUM": "base_rounded_total", "as": "total_value"},
		],
		filters=_filters(*filter_args),
		or_filters=_pending_or_filters(pending),
		group_by="posting_date",
		order_by="posting_date asc",
	):
		totals[getdate(row.posting_date)] = {
			"bills": cint(row.bills),
			"total_qty": flt(row.total_qty),
			"total_value": flt(row.total_value),
		}

	# an invoice with rounding disabled has a Rounded Total of 0: its Grand
	# Total is what it was billed for
	for row in frappe.get_list(
		"Sales Invoice",
		fields=["posting_date", {"SUM": "base_grand_total", "as": "total_value"}],
		filters=[
			*_filters(*filter_args),
			["base_rounded_total", "=", 0],
		],
		or_filters=_pending_or_filters(pending),
		group_by="posting_date",
	):
		day = totals.get(getdate(row.posting_date))
		if day:
			day["total_value"] += flt(row.total_value)
	return totals


def _fiscal_years() -> list:
	"""Every Fiscal Year as (name, start, end), by start date. get_all: the
	years themselves are no secret, and only shape the sums the user may see."""
	return [
		(fiscal_year.name, getdate(fiscal_year.year_start_date), getdate(fiscal_year.year_end_date))
		for fiscal_year in frappe.get_all(
			"Fiscal Year",
			fields=["name", "year_start_date", "year_end_date"],
			order_by="year_start_date asc",
		)
	]


def _april_year(day: datetime.date) -> str:
	"""The Apr-Mar year `day` is in, named as ERPNext names Fiscal Years:
	"2019-2020". For dates no Fiscal Year covers (logicx-front's choice)."""
	start = day.year if day.month >= 4 else day.year - 1
	return f"{start}-{start + 1}"


def _fiscal_year_of(day: datetime.date, fiscal_years: list) -> str:
	"""The name of the first Fiscal Year that covers `day`, else its Apr-Mar year."""
	for name, start, end in fiscal_years:
		if start <= day <= end:
			return name
	return _april_year(day)


def _fiscal_year_dates(fiscal_year: str, fiscal_years: list) -> tuple:
	"""The first and last date of the Fiscal Year named `fiscal_year`, or of the
	Apr-Mar year _april_year names so."""
	for name, start, end in fiscal_years:
		if name == fiscal_year:
			return start, end
	match = re.fullmatch(r"(\d{4})-(\d{4})", fiscal_year or "")
	if match and int(match[2]) == int(match[1]) + 1:
		return datetime.date(int(match[1]), 4, 1), datetime.date(int(match[2]), 3, 31)
	frappe.throw(
		_("There is no Fiscal Year {0}.").format(escape_html(fiscal_year or "")),
		frappe.DoesNotExistError,
	)


def _month_dates(month: str) -> tuple:
	"""The first and last date of `month`, "YYYY-MM"."""
	match = re.fullmatch(r"(\d{4})-(\d{2})", month or "")
	if not match or not 1 <= int(match[2]) <= 12:
		frappe.throw(_("Not a month: {0}").format(escape_html(month or "")))
	first = datetime.date(int(match[1]), int(match[2]), 1)
	return first, getdate(get_last_day(first))


@frappe.whitelist()
def get_sales_summary(
	group_by: str,
	fiscal_year: str | None = None,
	month: str | None = None,
	sales_person: str | None = None,
	customer: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Sales Invoices summed by period, oldest first.

	`group_by` "fiscal_year": every invoice, by Fiscal Year (a date none covers
	goes to its Apr-Mar year, "2019-2020"); "month": the invoices of
	`fiscal_year`, by month ("2026-11"); "date": the invoices of `month`
	("YYYY-MM"), by date ("2026-11-05"). Only periods with invoices are listed.
	Without a `fiscal_year` or `month`, the current one: the one Frappe's today
	(in its System Settings time zone) is in. `pending` and `returns` narrow
	the invoices as get_sales_invoices's do.

	`rows` holds each period's `period`, `bills` (how many invoices),
	`total_qty` and `total_value`. `fiscal_year` names the Fiscal Year the rows
	are in (for "date", the one the month's first day is in), and `month` the
	month ("date" only); each is None when it doesn't apply.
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
	for day, totals in _sum_by_date(from_date, to_date, sales_person, customer, pending, returns).items():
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
def get_sales_invoices(
	from_date: str | None = None,
	to_date: str | None = None,
	sales_person: str | None = None,
	customer: str | None = None,
	pending: str | None = None,
	returns: str = "exclude",
) -> dict:
	"""The submitted Sales Invoices posted from `from_date` to `to_date`,
	inclusive, in posting order. Without one of them, the range has no bound on
	that side; without both, every date's.

	`pending` "payment" narrows them to those with payment pending
	(_pending_or_filters), and "2nd_copy" to those no Invoice 2nd Copy links
	yet (_uncopied_invoices, read only until enough are found); without it,
	all of them. `returns` (one of RETURNS) "exclude", the default, leaves the
	returns (credit notes) out, "include" keeps them, and "only" keeps them
	alone.

	`rows` holds each invoice's `name`, `posting_date`, `customer`,
	`customer_name`, `sales_person` (its Sales Team's first; None without one),
	`total_qty` and `value`. `more` says the rows were cut at ROW_LIMIT: the
	newest ROW_LIMIT are sent, still oldest first (logicx-front's choice).
	"""
	_check_pending(pending)
	_check_returns(returns)

	# getdate(None) would be today
	from_date = getdate(from_date) if from_date else None
	to_date = getdate(to_date) if to_date else None
	filter_args = (from_date, to_date, sales_person, customer, returns)

	if pending == "2nd_copy":
		invoices = list(islice(_uncopied_invoices(filter_args, NEWEST_FIRST), ROW_LIMIT + 1))
	else:
		invoices = frappe.get_list(
			"Sales Invoice",
			fields=list(INVOICE_FIELDS),
			filters=_filters(*filter_args),
			or_filters=_pending_or_filters(pending),
			order_by=NEWEST_FIRST,
			limit=ROW_LIMIT + 1,
		)
	more = len(invoices) > ROW_LIMIT
	invoices = invoices[:ROW_LIMIT]
	# listed oldest first
	invoices.reverse()

	# each invoice's first Sales Team row. get_all: these are only the rows of
	# the invoices get_list has already let the user see.
	sales_persons = {}
	if invoices:
		sales_persons = {
			row.parent: row.sales_person
			for row in frappe.get_all(
				"Sales Team",
				fields=["parent", "sales_person"],
				filters={
					"parenttype": "Sales Invoice",
					"parent": ("in", [invoice.name for invoice in invoices]),
					"idx": 1,
				},
			)
		}

	return {
		"rows": [
			{
				"name": invoice.name,
				"posting_date": str(invoice.posting_date),
				"customer": invoice.customer,
				"customer_name": invoice.customer_name,
				"sales_person": sales_persons.get(invoice.name),
				"total_qty": flt(invoice.total_qty),
				"value": flt(invoice.base_rounded_total) or flt(invoice.base_grand_total),
			}
			for invoice in invoices
		],
		"more": more,
	}


@frappe.whitelist()
def search_customers(txt: str) -> dict:
	"""Customers whose ID or name contains `txt`, by name, at most
	CUSTOMER_LIMIT, disabled ones too (they have past sales). `rows` holds each
	one's `name` (its ID) and `customer_name`."""
	txt = (txt or "").strip()
	if not txt:
		return {"rows": []}
	pattern = f"%{txt}%"
	return {
		"rows": frappe.get_list(
			"Customer",
			fields=["name", "customer_name"],
			or_filters=[["name", "like", pattern], ["customer_name", "like", pattern]],
			order_by="customer_name asc",
			limit=CUSTOMER_LIMIT,
		)
	}
