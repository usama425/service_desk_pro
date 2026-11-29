"""ERPNext Sales Invoices for chargeable visits and AMC instalments, and the hooks that keep the links in sync."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from service_desk_pro.utils.settings import get_company, get_settings, require_setting

LINKED_DOCTYPES = ("AMC Contract", "Service Visit")


def tax_rows(template: str | None) -> list[dict]:
	"""Rows of a Sales Taxes and Charges Template, ready to append to an invoice."""
	if not template:
		return []
	rows = frappe.get_all(
		"Sales Taxes and Charges",
		filters={"parent": template, "parenttype": "Sales Taxes and Charges Template"},
		fields=["*"],
		order_by="idx",
	)
	skip = {
		"name",
		"parent",
		"parentfield",
		"parenttype",
		"idx",
		"owner",
		"creation",
		"modified",
		"modified_by",
		"docstatus",
	}
	return [{k: v for k, v in row.items() if k not in skip} for row in rows]


def selling_rate(item_code: str, price_list: str | None = None) -> float:
	price_list = price_list or get_settings().selling_price_list
	if not (item_code and price_list):
		return 0.0
	return flt(
		frappe.db.get_value(
			"Item Price",
			{"item_code": item_code, "price_list": price_list, "selling": 1, "customer": ("is", "not set")},
			"price_list_rate",
		)
	)


def make_sales_invoice(
	customer: str, items: list[dict], posting_date=None, due_date=None, links=None, remarks=None
):
	"""Draft (or submitted, per settings) Sales Invoice with our traceability links."""
	settings = get_settings()
	si = frappe.new_doc("Sales Invoice")
	si.customer = customer
	si.company = get_company()
	si.set_posting_time = 1
	si.posting_date = getdate(posting_date or nowdate())
	si.due_date = getdate(due_date) if due_date and getdate(due_date) >= si.posting_date else si.posting_date
	if remarks and si.meta.has_field("remarks"):
		si.remarks = remarks
	for field, value in (links or {}).items():
		if si.meta.has_field(field):
			si.set(field, value)
	for item in items:
		si.append(
			"items",
			{
				"item_code": item["item_code"],
				"qty": flt(item.get("qty") or 1),
				"rate": flt(item["rate"]),
				"price_list_rate": flt(item["rate"]),
				"description": item.get("description"),
				"cost_center": settings.cost_center,
			},
		)
	if settings.taxes_and_charges:
		si.taxes_and_charges = settings.taxes_and_charges
		si.set("taxes", tax_rows(settings.taxes_and_charges))
	si.set_missing_values()
	si.flags.ignore_permissions = True
	si.insert()
	if settings.auto_submit_invoices:
		si.submit()
	return si


def create_visit_invoice(visit) -> str | None:
	"""Invoice the chargeable parts, labour and call-out charge of a completed visit."""
	if flt(visit.total_chargeable) <= 0:
		return None
	if visit.sales_invoice and frappe.db.get_value("Sales Invoice", visit.sales_invoice, "docstatus") in (
		0,
		1,
	):
		frappe.throw(_("Sales Invoice {0} already exists for this visit.").format(visit.sales_invoice))
	settings = get_settings()
	items = [
		{"item_code": r.item_code, "qty": r.qty, "rate": r.rate, "description": r.item_name or r.item_code}
		for r in visit.spare_parts
		if r.is_chargeable and flt(r.amount) > 0
	]
	if flt(visit.labour_amount) > 0 or flt(visit.callout_charge) > 0:
		labour_item = require_setting("labour_item", "Labour Item")
		if flt(visit.labour_amount) > 0:
			items.append(
				{
					"item_code": labour_item,
					"qty": visit.labour_hours,
					"rate": settings.labour_rate,
					"description": _("Labour on {0}").format(visit.name),
				}
			)
		if flt(visit.callout_charge) > 0:
			items.append(
				{
					"item_code": labour_item,
					"qty": 1,
					"rate": visit.callout_charge,
					"description": _("Call-out charge, {0}").format(visit.name),
				}
			)
	si = make_sales_invoice(
		visit.customer,
		items,
		links={"service_visit": visit.name},
		remarks=_("Service visit {0}").format(visit.name),
	)
	visit.db_set("sales_invoice", si.name)
	return si.name


def create_amc_invoice(contract, row_name: str) -> str:
	"""Invoice one instalment of an AMC contract's billing plan."""
	row = next((r for r in contract.billing_schedule if r.name == row_name), None)
	if not row:
		frappe.throw(_("Billing row not found."))
	if row.sales_invoice and frappe.db.get_value("Sales Invoice", row.sales_invoice, "docstatus") in (0, 1):
		frappe.throw(
			_("Instalment due {0} is already invoiced in {1}.").format(
				frappe.format(row.due_date, "Date"), row.sales_invoice
			)
		)
	amc_item = require_setting("amc_item", "AMC Item")
	si = make_sales_invoice(
		contract.customer,
		[
			{
				"item_code": amc_item,
				"qty": 1,
				"rate": row.amount,
				"description": row.description or _("Annual maintenance contract {0}").format(contract.name),
			}
		],
		due_date=row.due_date,
		links={"amc_contract": contract.name},
		remarks=_("AMC {0}: instalment due {1}").format(contract.name, frappe.format(row.due_date, "Date")),
	)
	frappe.db.set_value("AMC Billing Schedule", row.name, "sales_invoice", si.name, update_modified=False)
	refresh_amc_billed(contract.name)
	return si.name


def refresh_amc_billed(contract: str | None):
	if not contract or not frappe.db.exists("AMC Contract", contract):
		return
	total = frappe.db.sql(
		"""select coalesce(sum(si.base_net_total), 0) from `tabSales Invoice` si
		where si.amc_contract = %s and si.docstatus = 1""",
		contract,
	)[0][0]
	frappe.db.set_value("AMC Contract", contract, "total_billed", flt(total), update_modified=False)


# ---------------------------------------------------------------- Sales Invoice hooks
def on_sales_invoice_submit(doc, method=None):
	if doc.get("amc_contract"):
		refresh_amc_billed(doc.amc_contract)


def on_sales_invoice_cancel(doc, method=None):
	# ERPNext resets ignore_linked_doctypes in its own on_cancel. Extend it so the submitted visit / contract
	# that points at this invoice does not block the cancellation; the links are cleared below instead.
	doc.ignore_linked_doctypes = (*tuple(doc.get("ignore_linked_doctypes") or ()), *LINKED_DOCTYPES)
	_unlink(doc)


def on_sales_invoice_trash(doc, method=None):
	_unlink(doc)


def _unlink(doc):
	frappe.db.sql(
		"update `tabAMC Billing Schedule` set sales_invoice = null where sales_invoice = %s", doc.name
	)
	frappe.db.sql("update `tabService Visit` set sales_invoice = null where sales_invoice = %s", doc.name)
	if doc.get("amc_contract"):
		refresh_amc_billed(doc.amc_contract)
