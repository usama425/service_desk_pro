# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, validate_email_address


class FieldTechnician(Document):
	def validate(self):
		self.technician_name = " ".join((self.technician_name or "").split())
		if self.email:
			self.email = validate_email_address(self.email.strip(), throw=True)
		if self.user:
			other = frappe.db.get_value("Field Technician", {"user": self.user, "name": ("!=", self.name)})
			if other:
				frappe.throw(_("User {0} is already linked to technician {1}.").format(self.user, other))
		seen = set()
		for row in self.skills:
			if row.skill in seen:
				frappe.throw(_("Skill {0} is listed twice.").format(row.skill))
			seen.add(row.skill)
			if not 1 <= cint(row.proficiency) <= 5:
				frappe.throw(_("Row {0}: proficiency must be between 1 and 5.").format(row.idx))
		territories = [r.territory for r in self.territories]
		if len(territories) != len(set(territories)):
			frappe.throw(_("A territory is listed twice."))
		if cint(self.max_open_tickets) < 0 or cint(self.max_daily_visits) < 0:
			frappe.throw(_("Capacity limits cannot be negative."))
		if self.warehouse and frappe.db.get_value("Warehouse", self.warehouse, "is_group"):
			frappe.throw(_("Choose a non-group warehouse."))
		if self.status != "Active" and not self.is_new() and self.has_value_changed("status"):
			open_tickets = frappe.db.count(
				"Service Ticket",
				{"assigned_technician": self.name, "status": ("in", ("Assigned", "In Progress"))},
			)
			if open_tickets:
				frappe.msgprint(
					_("{0} still has {1} open ticket(s). Reassign them from the Dispatch Board.").format(
						self.technician_name, open_tickets
					),
					indicator="orange",
					alert=True,
				)

	def on_update(self):
		if self.user and self.has_value_changed("user"):
			user = frappe.get_doc("User", self.user)
			if "Service Technician" not in frappe.get_roles(self.user):
				user.flags.ignore_permissions = True
				user.add_roles("Service Technician")
