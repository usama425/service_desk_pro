from frappe import _


def get_data():
	return {
		"fieldname": "technician",
		"non_standard_fieldnames": {"Service Ticket": "assigned_technician"},
		"transactions": [
			{"label": _("Work"), "items": ["Service Ticket", "Service Visit"]},
			{"label": _("Quality"), "items": ["Service Feedback"]},
		],
	}
