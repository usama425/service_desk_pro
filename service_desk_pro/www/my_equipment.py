from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import date_diff, getdate, nowdate

from service_desk_pro.utils.portal import build_context

no_cache = 1


def get_context(context):
	build_context(context, _("My Equipment"))
	today = getdate(nowdate())
	assets = frappe.get_all(
		"Installed Asset",
		filters={"customer": ("in", context.customers or [""])},
		fields=[
			"name",
			"item_name",
			"serial_number",
			"status",
			"coverage",
			"amc_contract",
			"amc_end_date",
			"warranty_expiry",
			"last_service_date",
			"next_preventive_date",
			"location_notes",
		],
		order_by="item_name",
	)
	for a in assets:
		a.warranty_days = date_diff(a.warranty_expiry, today) if a.warranty_expiry else None
		a.open_tickets = frappe.db.count(
			"Service Ticket", {"installed_asset": a.name, "status": ("not in", ("Closed", "Cancelled"))}
		)
	context.assets = assets
	contracts = frappe.get_all(
		"AMC Contract",
		filters={
			"customer": ("in", context.customers or [""]),
			"docstatus": 1,
			"status": ("in", ("Active", "Renewed")),
		},
		fields=["name", "contract_type", "start_date", "end_date", "status"],
		order_by="end_date asc",
	)
	for c in contracts:
		c.pdf = (
			"/api/method/frappe.utils.print_format.download_pdf?doctype=AMC%20Contract&name="
			+ quote(c.name)
			+ "&format=ServiceDesk%20AMC%20Contract"
		)
		c.days_left = date_diff(c.end_date, today)
	context.contracts = contracts
	context.upcoming = frappe.get_all(
		"Service Visit",
		filters={
			"customer": ("in", context.customers or [""]),
			"docstatus": 0,
			"status": "Scheduled",
			"scheduled_date": (">=", today),
		},
		fields=["scheduled_date", "scheduled_time", "visit_type", "item_name", "technician_name"],
		order_by="scheduled_date asc",
		limit=20,
	)
	return context
