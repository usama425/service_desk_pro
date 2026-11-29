from frappe import _


def get_data():
	return {
		"fieldname": "installed_asset",
		"transactions": [{"label": _("Service"), "items": ["Service Ticket", "Service Visit"]}],
	}
