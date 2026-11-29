from frappe import _


def get_data():
	return {
		"fieldname": "amc_contract",
		"transactions": [
			{"label": _("Visits"), "items": ["Service Visit"]},
			{"label": _("Billing"), "items": ["Sales Invoice"]},
		],
	}
