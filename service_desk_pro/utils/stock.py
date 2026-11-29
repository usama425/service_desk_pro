"""Spare parts used on a visit are issued from ERPNext stock with a Material Issue Stock Entry."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from service_desk_pro.utils.settings import get_company, setting


def default_warehouse(technician: str | None) -> str | None:
	own = frappe.db.get_value("Field Technician", technician, "warehouse") if technician else None
	return own or setting("default_warehouse")


def validate_spare_parts(visit):
	"""Called before a visit is completed: every stock part needs a usable warehouse; serial/batch parts are refused."""
	company = None
	for row in visit.spare_parts:
		if flt(row.qty) <= 0:
			frappe.throw(_("Row {0}: quantity must be greater than zero.").format(row.idx))
		item = frappe.get_cached_value(
			"Item",
			row.item_code,
			["is_stock_item", "has_serial_no", "has_batch_no", "disabled"],
			as_dict=True,
		)
		if not item or item.disabled:
			frappe.throw(_("Row {0}: item {1} is disabled or missing.").format(row.idx, row.item_code))
		if not item.is_stock_item:
			continue  # consumables / services are billed but not issued from stock
		if item.has_serial_no or item.has_batch_no:
			frappe.throw(
				_(
					"Row {0}: {1} is tracked by serial or batch number. Issue it with a manual Stock Entry and remove it from the visit."
				).format(row.idx, row.item_code)
			)
		if not row.warehouse:
			frappe.throw(_("Row {0}: choose the warehouse {1} is taken from.").format(row.idx, row.item_code))
		company = company or get_company()
		wh = frappe.get_cached_value("Warehouse", row.warehouse, ["company", "is_group"], as_dict=True)
		if not wh or wh.is_group or wh.company != company:
			frappe.throw(
				_("Row {0}: warehouse {1} must be a non-group warehouse of {2}.").format(
					row.idx, row.warehouse, company
				)
			)


def issue_spare_parts(visit) -> str | None:
	"""Create and submit the Stock Entry; ERPNext itself refuses if the stock is not there."""
	rows = [
		r
		for r in visit.spare_parts
		if flt(r.qty) > 0 and frappe.get_cached_value("Item", r.item_code, "is_stock_item")
	]
	if not rows:
		return None
	company = get_company()
	se = frappe.new_doc("Stock Entry")
	se.purpose = "Material Issue"
	se.set_stock_entry_type()
	se.company = company
	se.posting_date = nowdate()
	se.remarks = _("Spare parts used on {0} ({1})").format(visit.name, visit.customer_name or visit.customer)
	if se.meta.has_field("service_visit"):
		se.service_visit = visit.name
	cost_center = setting("cost_center")
	for row in rows:
		se.append(
			"items",
			{
				"item_code": row.item_code,
				"qty": flt(row.qty),
				"s_warehouse": row.warehouse,
				"cost_center": cost_center,
			},
		)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	return se.name


def cancel_stock_entry(name: str | None):
	if name and frappe.db.get_value("Stock Entry", name, "docstatus") == 1:
		se = frappe.get_doc("Stock Entry", name)
		se.flags.ignore_permissions = True
		se.cancel()
