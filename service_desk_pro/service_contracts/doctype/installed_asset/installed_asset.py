# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, getdate, nowdate

from service_desk_pro.utils.coverage import refresh_asset


class InstalledAsset(Document):
	def validate(self):
		self.serial_number = (self.serial_number or "").strip() or None
		if self.serial_number:
			duplicate = frappe.db.get_value(
				"Installed Asset",
				{"item_code": self.item_code, "serial_number": self.serial_number, "name": ("!=", self.name)},
			)
			if duplicate:
				frappe.throw(
					_("Serial number {0} of {1} is already registered as {2}.").format(
						self.serial_number, self.item_code, duplicate
					)
				)
		if (
			self.installation_date
			and self.warranty_expiry
			and getdate(self.warranty_expiry) < getdate(self.installation_date)
		):
			frappe.throw(_("Warranty Expiry cannot be before the Installation Date."))
		if self.installation_date and getdate(self.installation_date) > getdate(nowdate()):
			frappe.throw(_("Installation Date cannot be in the future."))
		if not self.territory:
			self.territory = frappe.db.get_value("Customer", self.customer, "territory")
		if not self.is_new() and self.has_value_changed("customer"):
			contract = frappe.db.get_value(
				"AMC Contract Asset",
				{"installed_asset": self.name, "parenttype": "AMC Contract", "docstatus": 1},
				"parent",
			)
			if contract and frappe.db.get_value("AMC Contract", contract, "status") == "Active":
				frappe.throw(
					_(
						"This asset is covered by active contract {0}; it cannot move to another customer."
					).format(contract)
				)

	def on_update(self):
		refresh_asset(self.name)

	@frappe.whitelist()
	def get_summary(self):
		today = getdate(nowdate())
		return {
			"coverage": self.coverage,
			"warranty_days_left": date_diff(self.warranty_expiry, today) if self.warranty_expiry else None,
			"open_tickets": frappe.db.count(
				"Service Ticket",
				{"installed_asset": self.name, "status": ("not in", ("Resolved", "Closed", "Cancelled"))},
			),
			"visits": frappe.db.count("Service Visit", {"installed_asset": self.name, "docstatus": 1}),
			"last_service_date": self.last_service_date,
			"next_preventive_date": self.next_preventive_date,
		}
