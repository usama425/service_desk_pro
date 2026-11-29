"""Desk notifications (with a realtime pop-up) and emails. Email is skipped when no outgoing account exists."""

import frappe


def can_send_email() -> bool:
	return bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))


def send_email(recipients, subject, template, args, reference=(None, None)) -> bool:
	recipients = sorted({r for r in recipients or [] if r})
	if not recipients or not can_send_email():
		return False
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args=args,
			reference_doctype=reference[0],
			reference_name=reference[1],
		)
		return True
	except Exception:
		frappe.log_error(title="ServiceDesk Pro: email failed")
		return False


def users_with_role(role: str) -> list[str]:
	users = frappe.get_all(
		"Has Role",
		filters={"role": role, "parenttype": "User", "parent": ("not in", ("Administrator", "Guest"))},
		pluck="parent",
		distinct=True,
	)
	return [u for u in users if frappe.db.get_value("User", u, "enabled")]


def notify(users, subject: str, message: str, doctype: str | None = None, name: str | None = None):
	"""Notification Log entry plus an instant pop-up in the desk (see public/js/service_desk_pro.js)."""
	users = sorted({u for u in users or [] if u and u not in ("Guest",)})
	if not users:
		return
	try:
		from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"subject": subject,
				"email_content": message,
				"document_type": doctype,
				"document_name": name,
				"from_user": frappe.session.user if frappe.session.user != "Guest" else "Administrator",
			},
		)
	except Exception:
		frappe.log_error(title="ServiceDesk Pro: notification failed")
	for user in users:
		frappe.publish_realtime(
			"service_desk_alert",
			{"subject": subject, "doctype": doctype, "name": name},
			user=user,
			after_commit=True,
		)


def ticket_contact_email(ticket) -> str | None:
	if ticket.contact_email:
		return ticket.contact_email
	if ticket.contact:
		return frappe.db.get_value("Contact", ticket.contact, "email_id")
	primary = frappe.db.get_value("Customer", ticket.customer, "customer_primary_contact")
	return frappe.db.get_value("Contact", primary, "email_id") if primary else None
