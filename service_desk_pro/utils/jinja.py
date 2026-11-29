import frappe


def get_service_settings():
	return frappe.get_cached_doc("Service Desk Settings")


def get_company_details(company=None):
	company = company or frappe.get_cached_doc("Service Desk Settings").company
	if not company:
		return frappe._dict()
	return frappe._dict(
		frappe.db.get_value(
			"Company",
			company,
			["company_name", "company_logo", "phone_no", "email", "website", "tax_id"],
			as_dict=True,
		)
		or {}
	)
