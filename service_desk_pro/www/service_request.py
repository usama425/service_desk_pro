from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import flt

from service_desk_pro.utils.portal import build_context, require_customer

no_cache = 1


def get_context(context):
	build_context(context, _("Service Request"))
	name = frappe.form_dict.get("ticket")
	if not name or not frappe.db.exists("Service Ticket", name):
		frappe.throw(_("Service request not found."), frappe.DoesNotExistError)
	ticket = frappe.get_doc("Service Ticket", name)
	require_customer(ticket.customer)
	context.ticket = ticket
	context.title = ticket.subject
	context.visits = frappe.get_all(
		"Service Visit",
		filters={"service_ticket": ticket.name, "docstatus": ("<", 2)},
		fields=[
			"name",
			"scheduled_date",
			"scheduled_time",
			"status",
			"technician_name",
			"docstatus",
			"visit_type",
		],
		order_by="scheduled_date asc",
	)
	for v in context.visits:
		v.pdf = (
			"/api/method/frappe.utils.print_format.download_pdf?doctype=Service%20Visit&name="
			+ quote(v.name)
			+ "&format=ServiceDesk%20Visit%20Report"
			if v.docstatus == 1
			else None
		)
	# only messages exchanged with the customer (Communications); internal comments stay internal
	context.messages = frappe.get_all(
		"Communication",
		filters={
			"reference_doctype": "Service Ticket",
			"reference_name": ticket.name,
			"communication_type": "Communication",
		},
		fields=["content", "sender_full_name", "sender", "sent_or_received", "creation"],
		order_by="creation asc",
	)
	context.feedback = frappe.db.get_value(
		"Service Feedback", {"service_ticket": ticket.name}, ["rating", "comments"], as_dict=True
	)
	context.feedback_stars = round(flt(context.feedback.rating) * 5) if context.feedback else 0
	context.can_rate = ticket.status in ("Resolved", "Closed") and not context.feedback
	context.is_new = frappe.form_dict.get("new") == "1"
	context.steps = ["Open", "Assigned", "In Progress", "Resolved", "Closed"]
	return context
