# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from service_desk_pro.utils.assignment import update_technician_stats
from service_desk_pro.utils.notify import notify, users_with_role

LOW_RATING = 0.4  # 2 stars out of 5 (Rating fields store 0-1)


class ServiceFeedback(Document):
	def validate(self):
		status = frappe.db.get_value("Service Ticket", self.service_ticket, "status")
		if status not in ("Resolved", "Closed"):
			frappe.throw(_("Feedback can be given once the ticket is resolved."))
		if not 0 < flt(self.rating) <= 1:
			frappe.throw(_("Please choose a rating."))
		self.customer, self.technician = frappe.db.get_value(
			"Service Ticket", self.service_ticket, ["customer", "assigned_technician"]
		)

	def after_insert(self):
		frappe.db.set_value(
			"Service Ticket", self.service_ticket, "feedback_rating", self.rating, update_modified=False
		)
		ticket = frappe.get_doc("Service Ticket", self.service_ticket)
		if ticket.status == "Resolved":
			ticket.status = "Closed"
			ticket.flags.ignore_permissions = True
			ticket.save()
		if self.technician:
			update_technician_stats(self.technician)
		if flt(self.rating) <= LOW_RATING:
			notify(
				users_with_role("Service Manager"),
				_("Low rating ({0}/5) on {1}").format(round(flt(self.rating) * 5), self.service_ticket),
				self.comments or _("No comment left."),
				"Service Ticket",
				self.service_ticket,
			)
