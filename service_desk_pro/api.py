"""Customer portal endpoints, dispatch board data and the Customer form's portal invite."""

import frappe
from frappe import _
from frappe.utils import cint, escape_html, getdate, nowdate, strip_html

from service_desk_pro.utils.calculations import OPEN_STATUSES, PRIORITY_ORDER
from service_desk_pro.utils.permissions import is_staff
from service_desk_pro.utils.portal import get_portal_customers, require_customer


# ---------------------------------------------------------------- customer portal
@frappe.whitelist(methods=["POST"])
def create_service_request(
	subject: str,
	description: str,
	installed_asset: str | None = None,
	category: str | None = None,
	priority: str | None = None,
):
	"""A customer raises a ticket from the portal. Assignment and SLA start immediately."""
	if not cint(frappe.db.get_single_value("Service Desk Settings", "allow_portal_tickets")):
		frappe.throw(_("Please call our service desk to raise a request."))
	customers = get_portal_customers()
	if not (subject or "").strip() or not strip_html(description or "").strip():
		frappe.throw(_("Please describe the problem."))
	customer = customers[0] if customers else None
	if installed_asset:
		customer = frappe.db.get_value("Installed Asset", installed_asset, "customer")
		require_customer(customer)
	if not customer:
		frappe.throw(_("Your login is not linked to a customer account."), frappe.PermissionError)
	if priority and priority not in PRIORITY_ORDER:
		priority = None
	if category and not frappe.db.exists("Ticket Category", category):
		category = None
	contact = (
		frappe.db.get_value(
			"Contact", {"user": frappe.session.user}, ["name", "email_id", "mobile_no"], as_dict=True
		)
		or {}
	)
	ticket = frappe.get_doc(
		{
			"doctype": "Service Ticket",
			"subject": escape_html(subject.strip())[:140],
			"description": escape_html(description.strip()).replace("\n", "<br>"),
			"customer": customer,
			"installed_asset": installed_asset,
			"category": category,
			"priority": priority,
			"raised_via": "Portal",
			"contact": contact.get("name"),
			"contact_email": contact.get("email_id") or frappe.session.user,
			"contact_phone": contact.get("mobile_no"),
		}
	)
	ticket.insert(ignore_permissions=True)
	return {"name": ticket.name, "resolution_by": ticket.resolution_by, "technician": ticket.technician_name}


def _portal_ticket(ticket: str):
	doc = frappe.get_doc("Service Ticket", ticket)
	require_customer(doc.customer)
	return doc


@frappe.whitelist(methods=["POST"])
def add_ticket_comment(ticket: str, message: str):
	"""Customer reply. A ticket waiting on the customer goes back to the technician (and its SLA clock restarts)."""
	doc = _portal_ticket(ticket)
	if doc.status in ("Closed", "Cancelled"):
		frappe.throw(_("This request is {0}. Please raise a new one.").format(_(doc.status)))
	text = escape_html((message or "").strip())
	if not text:
		frappe.throw(_("Write a message first."))
	frappe.get_doc(
		{
			"doctype": "Communication",
			"communication_type": "Communication",
			"communication_medium": "Other",
			"sent_or_received": "Received",
			"subject": _("Re: {0}").format(doc.subject),
			"content": text.replace("\n", "<br>"),
			"sender": frappe.session.user,
			"sender_full_name": frappe.utils.get_fullname(),
			"reference_doctype": "Service Ticket",
			"reference_name": doc.name,
		}
	).insert(ignore_permissions=True)
	if doc.status == "Waiting on Customer":
		doc.status = "In Progress"
		doc.flags.ignore_permissions = True
		doc.save()
	if doc.assigned_technician:
		from service_desk_pro.utils.notify import notify

		notify(
			[frappe.db.get_value("Field Technician", doc.assigned_technician, "user")],
			_("Customer replied on {0}").format(doc.name),
			strip_html(text)[:200],
			"Service Ticket",
			doc.name,
		)
	return True


@frappe.whitelist(methods=["POST"])
def submit_feedback(ticket: str, rating, comments: str | None = None, would_recommend: str | None = None):
	doc = _portal_ticket(ticket)
	stars = cint(rating)
	if not 1 <= stars <= 5:
		frappe.throw(_("Choose between 1 and 5 stars."))
	if frappe.db.exists("Service Feedback", {"service_ticket": doc.name}):
		frappe.throw(_("Thank you, you have already rated this request."))
	frappe.get_doc(
		{
			"doctype": "Service Feedback",
			"service_ticket": doc.name,
			"rating": stars / 5,  # Rating fields store 0-1
			"comments": escape_html((comments or "").strip()),
			"would_recommend": would_recommend if would_recommend in ("Yes", "No") else None,
		}
	).insert(ignore_permissions=True)
	return True


@frappe.whitelist()
def get_my_assets() -> list[dict]:
	customers = get_portal_customers()
	return frappe.get_all(
		"Installed Asset",
		filters={"customer": ("in", customers or [""]), "status": ("!=", "Decommissioned")},
		fields=["name", "item_name", "serial_number", "coverage"],
		order_by="item_name",
	)


# ---------------------------------------------------------------- dispatch board
def _descendant_territories(territory: str) -> list[str]:
	bounds = frappe.db.get_value("Territory", territory, ["lft", "rgt"])
	if not bounds or bounds[0] is None:
		return [territory]
	return frappe.get_all(
		"Territory", filters={"lft": (">=", bounds[0]), "rgt": ("<=", bounds[1])}, pluck="name"
	)


@frappe.whitelist()
def get_dispatch_board(territory: str | None = None) -> dict:
	if not is_staff():
		frappe.throw(
			_("Only service managers and dispatchers can open the dispatch board."), frappe.PermissionError
		)
	from service_desk_pro.utils.assignment import load_technicians

	filters = {"status": ("in", OPEN_STATUSES)}
	if territory:
		filters["territory"] = ("in", _descendant_territories(territory))
	tickets = frappe.get_all(
		"Service Ticket",
		filters=filters,
		fields=[
			"name",
			"subject",
			"customer_name",
			"priority",
			"status",
			"sla_status",
			"sla_used_percent",
			"resolution_by",
			"response_by",
			"assigned_technician",
			"technician_name",
			"territory",
			"category",
			"item_name",
			"opened_on",
		],
		order_by="resolution_by asc",
		limit_page_length=500,
	)
	today = getdate(nowdate())
	visits = frappe.get_all(
		"Service Visit",
		filters={"scheduled_date": today, "docstatus": ("<", 2), "status": ("not in", ("Cancelled",))},
		fields=[
			"name",
			"technician",
			"customer_name",
			"status",
			"scheduled_time",
			"visit_type",
			"service_ticket",
		],
		order_by="scheduled_time asc",
	)
	technicians = [t for t in load_technicians(on_date=today) if t["status"] != "Inactive"]
	for t in technicians:
		t["tickets"] = [k for k in tickets if k.assigned_technician == t["name"]]
		t["visits"] = [v for v in visits if v.technician == t["name"]]
	return {
		"unassigned": [k for k in tickets if not k.assigned_technician],
		"technicians": technicians,
		"counts": {
			"open": len(tickets),
			"unassigned": sum(1 for k in tickets if not k.assigned_technician),
			"at_risk": sum(1 for k in tickets if k.sla_status == "At Risk"),
			"breached": sum(1 for k in tickets if k.sla_status == "Breached"),
			"visits_today": len(visits),
		},
		"server_time": frappe.utils.now(),
	}


@frappe.whitelist(methods=["POST"])
def assign_ticket(ticket: str, technician: str):
	doc = frappe.get_doc("Service Ticket", ticket)
	doc.assign(technician)
	return {"name": doc.name, "technician_name": doc.technician_name}


# ---------------------------------------------------------------- Customer form (ERPNext)
@frappe.whitelist(methods=["POST"])
def invite_customer_user(customer: str, contact: str | None = None) -> str:
	"""Give a customer contact a portal login (website user with the Customer role, linked on the Contact)."""
	frappe.has_permission("Customer", "write", customer, throw=True)
	from service_desk_pro.utils.notify import can_send_email

	if not contact:
		contact = frappe.db.get_value(
			"Customer", customer, "customer_primary_contact"
		) or frappe.db.get_value(
			"Dynamic Link",
			{"link_doctype": "Customer", "link_name": customer, "parenttype": "Contact"},
			"parent",
		)
	if not contact:
		frappe.throw(_("Add a contact with an email address to this customer first."))
	contact_doc = frappe.get_doc("Contact", contact)
	if not any(l.link_doctype == "Customer" and l.link_name == customer for l in contact_doc.links):
		frappe.throw(_("Contact {0} is not linked to {1}.").format(contact, customer))
	if not contact_doc.email_id:
		frappe.throw(_("Contact {0} has no email address.").format(contact))
	email_ok = can_send_email()
	user_name = contact_doc.user or frappe.db.exists("User", contact_doc.email_id)
	if user_name:
		user = frappe.get_doc("User", user_name)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": contact_doc.email_id,
				"first_name": contact_doc.first_name or contact_doc.email_id,
				"last_name": contact_doc.last_name,
				"user_type": "Website User",
				"send_welcome_email": int(email_ok),
			}
		)
		user.flags.ignore_permissions = True
		user.insert()
	user.flags.ignore_permissions = True
	user.add_roles("Customer")
	if contact_doc.user != user.name:
		contact_doc.user = user.name
		contact_doc.flags.ignore_permissions = True
		contact_doc.save()
	if not email_ok:
		frappe.msgprint(
			_(
				"Portal login {0} created, but no outgoing email account is set up, so no welcome email was sent."
			).format(frappe.bold(user.name)),
			indicator="orange",
		)
	return user.name
