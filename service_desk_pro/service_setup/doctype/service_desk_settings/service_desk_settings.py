# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from service_desk_pro.utils.calculations import DAY_INDEX, to_minutes

DEFAULT_ITEMS = {
	# settings field: (item code, item name, preferred UOMs)
	"labour_item": ("SDP-LABOUR", "Service Labour", ("Hour", "Nos")),
	"amc_item": ("SDP-AMC", "Annual Maintenance Contract", ("Nos", "Unit")),
}


class ServiceDeskSettings(Document):
	def validate(self):
		if to_minutes(self.business_hours_end or "18:00") <= to_minutes(self.business_hours_start or "09:00"):
			frappe.throw(_("Business Hours End must be after Business Hours Start."))
		days = [d.strip().title() for d in (self.working_days or "").splitlines() if d.strip()]
		bad = [d for d in days if d not in DAY_INDEX]
		if bad:
			frappe.throw(_("Unknown working day(s): {0}").format(", ".join(bad)))
		if not days:
			frappe.throw(_("Add at least one working day."))
		self.working_days = "\n".join(dict.fromkeys(days))
		for field in ("at_risk_percent",):
			if not 0 < flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 1 and 100.").format(_(self.meta.get_label(field))))
		for field in (
			"default_max_open_tickets",
			"auto_close_days",
			"visit_lead_days",
			"amc_invoice_days_before",
			"renewal_alert_days",
		):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		self.validate_company_links()

	def validate_company_links(self):
		if not self.company:
			return
		if (
			self.default_warehouse
			and frappe.db.get_value("Warehouse", self.default_warehouse, "company") != self.company
		):
			frappe.throw(
				_("Warehouse {0} does not belong to {1}.").format(self.default_warehouse, self.company)
			)
		if (
			self.cost_center
			and frappe.db.get_value("Cost Center", self.cost_center, "company") != self.company
		):
			frappe.throw(_("Cost Center {0} does not belong to {1}.").format(self.cost_center, self.company))
		for field in ("labour_item", "amc_item"):
			if self.get(field) and frappe.db.get_value("Item", self.get(field), "is_stock_item"):
				frappe.throw(
					_("{0} must be a non-stock (service) item.").format(frappe.bold(self.get(field)))
				)

	def on_update(self):
		from service_desk_pro.utils.settings import reset_schedule_cache

		reset_schedule_cache()

	@frappe.whitelist()
	def setup_defaults(self):
		self.check_permission("write")
		if not self.company:
			frappe.throw(_("Select a Company first."))
		self.save()
		return create_defaults()


def _item_group() -> str | None:
	for name in ("Services", "All Item Groups"):
		if frappe.db.exists("Item Group", name):
			return name
	return frappe.db.get_value("Item Group", {"is_group": 1}, "name", order_by="lft asc")


def create_defaults() -> list[str]:
	"""Create the service items used on invoices (safe to run more than once; never overwrites settings)."""
	settings = frappe.get_single("Service Desk Settings")
	created = []
	group = _item_group()
	for field, (code, name, uoms) in DEFAULT_ITEMS.items():
		if settings.get(field):
			continue
		item = frappe.db.exists("Item", code) or frappe.db.get_value("Item", {"item_code": code}, "name")
		if not item:
			uom = next((u for u in uoms if frappe.db.exists("UOM", u)), None) or frappe.db.get_value(
				"UOM", {}, "name"
			)
			if not (group and uom):
				continue
			item = (
				frappe.get_doc(
					{
						"doctype": "Item",
						"item_code": code,
						"item_name": name,
						"item_group": group,
						"stock_uom": uom,
						"is_stock_item": 0,
						"is_sales_item": 1,
						"include_item_in_manufacturing": 0,
						"description": _("{0} (ServiceDesk Pro)").format(name),
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
			created.append(_("Item {0}").format(item))
		settings.set(field, item)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)
	return created
