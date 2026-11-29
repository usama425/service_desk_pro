from frappe import _


def get_data():
	return {
		"fieldname": "service_visit",
		"transactions": [{"label": _("ERPNext"), "items": ["Stock Entry", "Sales Invoice"]}],
	}
