# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ServiceChecklist(Document):
	def validate(self):
		tasks = [(r.task or "").strip().lower() for r in self.items]
		if len(tasks) != len(set(tasks)):
			frappe.throw(_("A task is listed twice."))


def checklist_rows(checklist: str | None) -> list[dict]:
	if not checklist:
		return []
	return [
		{"task": r.task, "requires_reading": r.requires_reading, "unit": r.unit, "mandatory": r.mandatory}
		for r in frappe.get_all(
			"Service Checklist Item",
			filters={"parent": checklist, "parenttype": "Service Checklist"},
			fields=["task", "requires_reading", "unit", "mandatory"],
			order_by="idx",
		)
	]
