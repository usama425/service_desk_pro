# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from itertools import pairwise

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class ServiceSLAPolicy(Document):
	def validate(self):
		seen = set()
		for row in self.priorities:
			if row.priority in seen:
				frappe.throw(_("Priority {0} is listed twice.").format(row.priority))
			seen.add(row.priority)
			if flt(row.response_hours) <= 0 or flt(row.resolution_hours) <= 0:
				frappe.throw(
					_("Row {0}: response and resolution times must be greater than zero.").format(row.idx)
				)
			if flt(row.response_hours) > flt(row.resolution_hours):
				frappe.throw(
					_("Row {0}: the response time cannot be longer than the resolution time.").format(row.idx)
				)
		levels = [cint(r.level) for r in self.escalation_levels]
		if len(levels) != len(set(levels)):
			frappe.throw(_("Each escalation level number must be unique."))
		ordered = sorted(self.escalation_levels, key=lambda r: cint(r.level))
		for previous, current in pairwise(ordered):
			if flt(current.trigger_percent) <= flt(previous.trigger_percent):
				frappe.throw(
					_("Escalation level {0} must trigger later than level {1}.").format(
						current.level, previous.level
					)
				)
		for row in self.escalation_levels:
			if flt(row.trigger_percent) <= 0:
				frappe.throw(_("Row {0}: the trigger must be above 0%.").format(row.idx))

	def on_update(self):
		if self.is_default:
			frappe.db.sql(
				"update `tabService SLA Policy` set is_default = 0 where name != %s and is_default = 1",
				self.name,
			)
