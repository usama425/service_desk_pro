"""Add ServiceDesk Pro documents to ERPNext's Customer and Item dashboards (override_doctype_dashboards hook)."""

from frappe import _


def customer_dashboard(data):
	data.setdefault("transactions", []).append(
		{
			"label": _("Field Service"),
			"items": ["Installed Asset", "AMC Contract", "Service Ticket", "Service Visit"],
		}
	)
	return data


def item_dashboard(data):
	data.setdefault("transactions", []).append({"label": _("Field Service"), "items": ["Installed Asset"]})
	return data
