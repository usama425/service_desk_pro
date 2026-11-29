"""Row-level permissions.

* Service Managers and Dispatchers see everything.
* Technicians (desk users) see and work on the tickets and visits assigned to them.
* Customers (ERPNext portal users) see only their own company's assets, contracts, tickets, completed visits and
  feedback. A login belongs to a customer through a Contact linked to that Customer or the Customer's Portal Users.
"""

import frappe

STAFF_ROLES = {"System Manager", "Service Manager", "Service Dispatcher"}


def _roles(user=None) -> set:
	return set(frappe.get_roles(user or frappe.session.user))


def is_staff(user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(_roles(user) & STAFF_ROLES)


def is_technician_only(user=None) -> bool:
	user = user or frappe.session.user
	return not is_staff(user) and "Service Technician" in _roles(user)


def is_customer_only(user=None) -> bool:
	user = user or frappe.session.user
	if user == "Guest" or is_staff(user) or "Service Technician" in _roles(user):
		return False
	return "Customer" in _roles(user) or frappe.db.get_value("User", user, "user_type") == "Website User"


def has_app_permission() -> bool:
	return is_staff() or "Service Technician" in _roles()


def get_technician_for_user(user=None) -> str | None:
	return frappe.db.get_value("Field Technician", {"user": user or frappe.session.user}, "name")


def get_customers_for_user(user=None) -> list[str]:
	"""Customers a portal login may act for (Contact links and Customer → Portal Users)."""
	user = user or frappe.session.user
	via_contact = frappe.db.sql(
		"""select distinct dl.link_name from `tabContact` c
		join `tabDynamic Link` dl on dl.parent = c.name and dl.parenttype = 'Contact'
		where c.user = %s and dl.link_doctype = 'Customer'""",
		user,
		pluck=True,
	)
	# ERPNext 15 added a Portal Users table to Customer
	via_portal = (
		frappe.get_all("Portal User", filters={"user": user, "parenttype": "Customer"}, pluck="parent")
		if frappe.db.table_exists("Portal User")
		else []
	)
	return sorted(set(via_contact) | set(via_portal))


def _in(values) -> str:
	return "({})".format(", ".join(frappe.db.escape(v) for v in values)) if values else "('')"


def _esc(value) -> str:
	return frappe.db.escape(value or "")


# ---------------------------------------------------------------- list filters
def ticket_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		return f"`tabService Ticket`.`assigned_technician` = {_esc(get_technician_for_user(user))}"
	if is_customer_only(user):
		return f"`tabService Ticket`.`customer` in {_in(get_customers_for_user(user))}"
	return ""


def visit_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		return f"`tabService Visit`.`technician` = {_esc(get_technician_for_user(user))}"
	if is_customer_only(user):
		return f"`tabService Visit`.`customer` in {_in(get_customers_for_user(user))} and `tabService Visit`.`docstatus` = 1"
	return ""


def asset_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_customer_only(user):
		return f"`tabInstalled Asset`.`customer` in {_in(get_customers_for_user(user))}"
	return ""


def amc_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_customer_only(user):
		return f"`tabAMC Contract`.`customer` in {_in(get_customers_for_user(user))} and `tabAMC Contract`.`docstatus` = 1"
	return ""


def feedback_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		return f"`tabService Feedback`.`technician` = {_esc(get_technician_for_user(user))}"
	if is_customer_only(user):
		return f"`tabService Feedback`.`customer` in {_in(get_customers_for_user(user))}"
	return ""


# ---------------------------------------------------------------- document checks
def has_ticket_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		if ptype == "create":
			return True
		return bool(doc.get("assigned_technician")) and doc.assigned_technician == get_technician_for_user(
			user
		)
	if is_customer_only(user):
		return ptype in ("read", "print") and doc.customer in get_customers_for_user(user)
	return True


def has_visit_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		if ptype == "create":
			return True
		return doc.get("technician") == get_technician_for_user(user)
	if is_customer_only(user):
		return (
			ptype in ("read", "print") and doc.docstatus == 1 and doc.customer in get_customers_for_user(user)
		)
	return True


def has_customer_doc_permission(doc, ptype=None, user=None):
	"""Installed Asset and AMC Contract: customers read their own (submitted contracts only)."""
	user = user or frappe.session.user
	if not is_customer_only(user):
		return True
	if ptype not in ("read", "print") or doc.customer not in get_customers_for_user(user):
		return False
	return doc.doctype != "AMC Contract" or doc.docstatus == 1


def has_feedback_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_technician_only(user):
		return ptype == "read" and doc.technician == get_technician_for_user(user)
	if is_customer_only(user):
		return ptype in ("read", "print") and doc.customer in get_customers_for_user(user)
	return True


def unlink_user_on_delete(doc, method=None):
	frappe.db.set_value("Field Technician", {"user": doc.name}, "user", None)
