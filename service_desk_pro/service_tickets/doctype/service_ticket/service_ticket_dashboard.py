from frappe import _


def get_data():
	return {
		"fieldname": "service_ticket",
		"transactions": [
			{"label": _("Field Work"), "items": ["Service Visit"]},
			{"label": _("Customer"), "items": ["Service Feedback"]},
		],
	}
