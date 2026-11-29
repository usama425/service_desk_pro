import frappe
from frappe import _

from service_desk_pro.utils.permissions import get_customers_for_user, is_staff


def get_portal_customers() -> list[str]:
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in to continue."), frappe.PermissionError)
	customers = get_customers_for_user()
	if not customers and not is_staff():
		frappe.throw(
			_("Your login is not linked to a customer account. Please contact our service desk."),
			frappe.PermissionError,
		)
	return customers


def require_customer(customer: str) -> str:
	if is_staff() or customer in get_customers_for_user():
		return customer
	frappe.throw(_("You do not have access to this record."), frappe.PermissionError)


def build_context(context, title: str):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + frappe.local.request.path
		raise frappe.Redirect
	context.customers = get_portal_customers()
	context.no_cache = 1
	context.show_sidebar = True
	context.title = title
	context.settings = frappe.get_cached_doc("Service Desk Settings")
	return context
