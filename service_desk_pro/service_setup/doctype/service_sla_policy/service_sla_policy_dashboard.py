from frappe import _


def get_data():
	return {
		"fieldname": "sla_policy",
		"transactions": [{"label": _("Used By"), "items": ["Service Ticket", "AMC Contract"]}],
	}
