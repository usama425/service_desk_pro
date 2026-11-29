# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class TicketCategory(Document):
	def validate(self):
		if flt(self.expected_hours) < 0:
			frappe.throw(_("Expected hours cannot be negative."))
