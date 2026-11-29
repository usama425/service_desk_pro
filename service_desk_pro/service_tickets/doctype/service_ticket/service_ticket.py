# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url, getdate, now_datetime, strip_html

from service_desk_pro.utils import sla
from service_desk_pro.utils.assignment import (
	best_technician_for_ticket,
	sync_assignment,
	update_technician_stats,
)
from service_desk_pro.utils.calculations import can_transition
from service_desk_pro.utils.coverage import coverage_for, refresh_asset
from service_desk_pro.utils.notify import send_email, ticket_contact_email
from service_desk_pro.utils.permissions import is_staff
from service_desk_pro.utils.settings import setting_int

DONE = ("Resolved", "Closed", "Cancelled")


class ServiceTicket(Document):
	def before_insert(self):
		# customer, territory and site come from the asset first: assignment depends on the territory
		self.set_customer_details()
		self.opened_on = self.opened_on or now_datetime()
		if self.status not in ("Open", "Assigned"):
			self.status = "Open"
		category = (
			frappe.db.get_value("Ticket Category", self.category, ["default_priority"], as_dict=True)
			if self.category
			else None
		)
		self.priority = self.priority or (category.default_priority if category else None) or "Medium"
		cov = coverage_for(self.installed_asset, self.opened_on) if self.installed_asset else None
		if cov:
			self.coverage, self.amc_contract = cov["coverage"], cov["amc_contract"]
		self.sla_policy = self.sla_policy or (cov or {}).get("sla_policy") or sla.default_policy()
		sla.apply_deadlines(self)
		if not self.assigned_technician and setting_int("auto_assign", 1):
			candidate = best_technician_for_ticket(self)
			if candidate:
				self.assigned_technician = candidate["name"]
				self.assignment_note = _("Auto-assigned: {0}").format(candidate["reason"])

	def validate(self):
		self.set_customer_details()
		before = self.get_doc_before_save()
		if before and not can_transition(before.status, self.status):
			frappe.throw(
				_("A ticket cannot go from {0} to {1}.").format(
					frappe.bold(_(before.status)), frappe.bold(_(self.status))
				),
				title=_("Not Allowed"),
			)
		self.couple_status_and_assignment(before)
		if before and (before.priority != self.priority or before.sla_policy != self.sla_policy):
			sla.apply_deadlines(self)
		self.track_hold(before)
		self.stamp_milestones(before)
		self.is_chargeable = int(self.coverage == "Chargeable")
		sla.refresh(self)

	def set_customer_details(self):
		if self.installed_asset:
			asset = frappe.db.get_value(
				"Installed Asset",
				self.installed_asset,
				["customer", "territory", "address", "site_contact", "status"],
				as_dict=True,
			)
			if self.customer and asset.customer != self.customer:
				frappe.throw(
					_("Installed Asset {0} belongs to another customer.").format(self.installed_asset)
				)
			self.customer = self.customer or asset.customer
			self.territory = self.territory or asset.territory
			self.address = self.address or asset.address
			self.contact = self.contact or asset.site_contact
		if not self.territory and self.customer:
			self.territory = frappe.db.get_value("Customer", self.customer, "territory")
		if self.contact and not (self.contact_email and self.contact_phone):
			info = (
				frappe.db.get_value("Contact", self.contact, ["email_id", "mobile_no", "phone"], as_dict=True)
				or {}
			)
			self.contact_email = self.contact_email or info.get("email_id")
			self.contact_phone = self.contact_phone or info.get("mobile_no") or info.get("phone")

	def couple_status_and_assignment(self, before):
		if self.assigned_technician and self.status == "Open":
			self.status = "Assigned"
		elif not self.assigned_technician and self.status == "Assigned":
			self.status = "Open"
		previous = before.assigned_technician if before else None
		if self.assigned_technician != previous:
			self.assigned_on = now_datetime() if self.assigned_technician else None
			if (
				self.assigned_technician
				and frappe.db.get_value("Field Technician", self.assigned_technician, "status") != "Active"
			):
				frappe.throw(_("Technician {0} is not active.").format(self.assigned_technician))

	def track_hold(self, before):
		old = before.status if before else None
		if self.status == "Waiting on Customer" and old != "Waiting on Customer":
			sla.pause(self)
		elif old == "Waiting on Customer" and self.status != "Waiting on Customer":
			sla.resume(self)

	def stamp_milestones(self, before):
		now = now_datetime()
		old = before.status if before else None
		if (
			self.status in ("In Progress", "Waiting on Customer", "Resolved", "Closed")
			and not self.first_responded_on
		):
			self.first_responded_on = now
		if old in ("Resolved", "Closed") and self.status == "In Progress":
			# reopened
			self.resolved_on = self.closed_on = None
		if self.status in ("Resolved", "Closed") and not self.resolved_on:
			if not strip_html(self.resolution_details or "").strip():
				frappe.throw(_("Describe how the problem was resolved."), title=_("Resolution Needed"))
			self.resolved_on = now
		if self.status == "Closed" and not self.closed_on:
			self.closed_on = now
		if self.status == "Cancelled" and not (self.cancellation_reason or "").strip():
			frappe.throw(_("Give a reason for cancelling the ticket."))

	def on_update(self):
		before = self.get_doc_before_save()
		previous_tech = before.assigned_technician if before else None
		if self.assigned_technician != previous_tech:
			sync_assignment(self, previous_tech)
		elif before and before.status != self.status and self.assigned_technician:
			update_technician_stats(self.assigned_technician)
		if not before:
			if self.installed_asset:
				refresh_asset(self.installed_asset)
			self.notify_customer("created")
			return
		if before.status != self.status:
			if self.status in DONE:
				from frappe.desk.form.assign_to import close_all_assignments

				close_all_assignments(self.doctype, self.name, ignore_permissions=True)
			if self.status in ("Resolved", "Waiting on Customer", "Cancelled"):
				self.notify_customer(self.status)

	def after_delete(self):
		if self.installed_asset:
			refresh_asset(self.installed_asset)

	def notify_customer(self, event: str):
		if not setting_int("notify_customer", 1):
			return
		email = ticket_contact_email(self)
		if not email:
			return
		send_email(
			[email],
			_("[{0}] {1}").format(self.name, self.subject),
			"ticket_update",
			{
				"ticket": self,
				"event": event,
				"portal_link": get_url(f"/service-request?ticket={self.name}"),
				"ask_feedback": event == "Resolved" and setting_int("request_feedback", 1),
			},
			reference=(self.doctype, self.name),
		)

	# ------------------------------------------------------------ desk actions
	def _require_staff(self):
		self.check_permission("write")
		if not is_staff():
			frappe.throw(
				_("Only service managers and dispatchers can assign tickets."), frappe.PermissionError
			)

	@frappe.whitelist()
	def auto_assign(self):
		self._require_staff()
		candidate = best_technician_for_ticket(
			self, exclude=[self.assigned_technician] if self.assigned_technician else []
		)
		if not candidate:
			frappe.throw(
				_("No active technician has the required skill, covers the territory and has capacity.")
			)
		self.assigned_technician = candidate["name"]
		self.assignment_note = _("Auto-assigned: {0}").format(candidate["reason"])
		self.save()
		return candidate

	@frappe.whitelist()
	def assign(self, technician: str, note: str | None = None):
		self._require_staff()
		if self.status in DONE:
			frappe.throw(_("This ticket is already {0}.").format(_(self.status)))
		self.assigned_technician = technician
		self.assignment_note = note or _("Assigned by {0}").format(frappe.utils.get_fullname())
		self.save()

	@frappe.whitelist()
	def schedule_visit(self, scheduled_date, scheduled_time=None, technician: str | None = None):
		"""Book a breakdown visit for this ticket (the visit inherits the customer, asset and checklist)."""
		self.check_permission("write")
		if self.status in DONE:
			frappe.throw(_("This ticket is already {0}.").format(_(self.status)))
		technician = technician or self.assigned_technician
		if not technician:
			frappe.throw(_("Assign a technician first."))
		if getdate(scheduled_date) < getdate(now_datetime()):
			frappe.throw(_("The visit date cannot be in the past."))
		visit = frappe.get_doc(
			{
				"doctype": "Service Visit",
				"visit_type": "Installation"
				if (self.category or "").lower().startswith("install")
				else "Breakdown",
				"service_ticket": self.name,
				"customer": self.customer,
				"installed_asset": self.installed_asset,
				"technician": technician,
				"scheduled_date": scheduled_date,
				"scheduled_time": scheduled_time,
			}
		).insert()
		if technician != self.assigned_technician and is_staff():
			self.assigned_technician = technician
		if self.status in ("Open", "Assigned"):
			self.status = "In Progress"
		self.save()
		return visit.name

	@frappe.whitelist()
	def change_status(
		self,
		status: str,
		resolution: str | None = None,
		root_cause: str | None = None,
		reason: str | None = None,
	):
		self.check_permission("write")
		if status == "Cancelled" and not is_staff():
			frappe.throw(
				_("Only service managers and dispatchers can cancel tickets."), frappe.PermissionError
			)
		if resolution:
			self.resolution_details = resolution
		if root_cause:
			self.root_cause = root_cause
		if reason:
			self.cancellation_reason = reason
		self.status = status
		self.save()

	@frappe.whitelist()
	def reply_to_customer(self, message: str, wait_for_customer: int = 0):
		"""Message shown in the customer portal (and emailed when an outgoing account exists)."""
		self.check_permission("write")
		if not strip_html(message or "").strip():
			frappe.throw(_("Write a message first."))
		from frappe.core.doctype.communication.email import make

		from service_desk_pro.utils.notify import can_send_email

		email = ticket_contact_email(self)
		send = bool(email and can_send_email())
		make(
			doctype=self.doctype,
			name=self.name,
			content=message,
			subject=_("Re: [{0}] {1}").format(self.name, self.subject),
			sent_or_received="Sent",
			recipients=email if send else None,
			communication_medium="Email" if send else "Other",
			send_email=send,
		)
		changed = False
		if not self.first_responded_on:
			# a reply to the customer is a response for the SLA
			self.first_responded_on = now_datetime()
			changed = True
		if int(wait_for_customer or 0) and self.status in ("Assigned", "In Progress"):
			self.status = "Waiting on Customer"
			changed = True
		if changed:
			self.save()
		return send

	@frappe.whitelist()
	def get_suggestions(self):
		from service_desk_pro.utils.assignment import get_ticket_suggestions

		return get_ticket_suggestions(self.name)
