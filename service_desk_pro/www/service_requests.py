import frappe
from frappe import _

from service_desk_pro.utils.portal import build_context

no_cache = 1


def get_context(context):
	build_context(context, _("Service Requests"))
	status = frappe.form_dict.get("status") or "open"
	filters = {"customer": ("in", context.customers or [""])}
	if status == "open":
		filters["status"] = ("not in", ("Closed", "Cancelled"))
	context.tickets = frappe.get_all(
		"Service Ticket",
		filters=filters,
		fields=[
			"name",
			"subject",
			"status",
			"priority",
			"opened_on",
			"resolution_by",
			"sla_status",
			"technician_name",
			"item_name",
		],
		order_by="opened_on desc",
		limit=100,
	)
	context.assets = frappe.get_all(
		"Installed Asset",
		filters={"customer": ("in", context.customers or [""]), "status": ("!=", "Decommissioned")},
		fields=["name", "item_name", "serial_number", "coverage"],
		order_by="item_name",
	)
	context.categories = frappe.get_all("Ticket Category", pluck="name", order_by="name")
	context.status_filter = status
	context.preselect_asset = frappe.form_dict.get("asset")
	return context
