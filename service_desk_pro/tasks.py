"""Scheduled jobs. Every record is handled and committed on its own: one bad record never stops a run."""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, get_url, getdate, now_datetime, nowdate

from service_desk_pro.utils import sla
from service_desk_pro.utils.calculations import OPEN_STATUSES
from service_desk_pro.utils.notify import notify, send_email, users_with_role
from service_desk_pro.utils.settings import setting, setting_int


def _run_safely(title, fn, *args):
	try:
		fn(*args)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"ServiceDesk Pro: {title}")


# ---------------------------------------------------------------- every 10 minutes
def check_sla():
	"""Refresh every open ticket's SLA status and fire any escalation level that has become due."""
	now = now_datetime()
	for name in frappe.get_all("Service Ticket", filters={"status": ("in", OPEN_STATUSES)}, pluck="name"):
		_run_safely("SLA check", _check_ticket, name, now)


def _check_ticket(name, now):
	ticket = frappe.get_doc("Service Ticket", name)
	changed = sla.refresh(ticket, now)
	fired = sla.escalate(ticket, now)
	if fired:
		ticket.flags.ignore_permissions = True
		ticket.save()  # reassignment / priority change go through the normal validations and hooks
	elif changed:
		ticket.db_set(
			{
				"sla_status": ticket.sla_status,
				"sla_used_percent": ticket.sla_used_percent,
				"response_sla_met": ticket.response_sla_met,
			},
			update_modified=False,
		)


# ---------------------------------------------------------------- hourly
def assign_waiting_tickets():
	"""Tickets nobody could take when they came in get another try (technicians come back from leave, free up)."""
	if not setting_int("auto_assign", 1):
		return
	for name in frappe.get_all(
		"Service Ticket", filters={"status": "Open", "assigned_technician": ("is", "not set")}, pluck="name"
	):
		_run_safely("auto-assign", _assign, name)


def _assign(name):
	from service_desk_pro.utils.assignment import best_technician_for_ticket

	ticket = frappe.get_doc("Service Ticket", name)
	candidate = best_technician_for_ticket(ticket)
	if candidate:
		ticket.assigned_technician = candidate["name"]
		ticket.assignment_note = _("Auto-assigned: {0}").format(candidate["reason"])
		ticket.flags.ignore_permissions = True
		ticket.save()


# ---------------------------------------------------------------- daily
def update_amc_status():
	today = getdate(nowdate())
	for row in frappe.get_all(
		"AMC Contract",
		filters={"docstatus": 1, "status": ("in", ("Active", "Renewed")), "end_date": ("<", today)},
		fields=["name", "status"],
	):
		_run_safely("AMC status", _expire_contract, row.name, row.status)
	# warranty expiry changes coverage too
	for asset in frappe.get_all(
		"Installed Asset", filters={"coverage": "Warranty", "warranty_expiry": ("<", today)}, pluck="name"
	):
		_run_safely("asset coverage", _refresh_asset, asset)


def _expire_contract(name, status):
	from service_desk_pro.utils.coverage import refresh_asset

	if status == "Active":
		frappe.db.set_value("AMC Contract", name, "status", "Expired", update_modified=False)
	for asset in frappe.get_all(
		"AMC Contract Asset", filters={"parent": name, "parenttype": "AMC Contract"}, pluck="installed_asset"
	):
		refresh_asset(asset)


def _refresh_asset(asset):
	from service_desk_pro.utils.coverage import refresh_asset

	refresh_asset(asset)


def create_preventive_visits():
	"""Turn AMC visit-plan rows that fall within the lead time into Service Visits with a technician."""
	for row in due_plan_rows():
		_run_safely("preventive visit", _create_visit, row)


def due_plan_rows() -> list[dict]:
	horizon = add_days(nowdate(), setting_int("visit_lead_days", 7))
	return frappe.db.sql(
		"""select s.name, s.planned_date, s.installed_asset, c.name as contract, c.customer
		from `tabAMC Visit Schedule` s
		join `tabAMC Contract` c on c.name = s.parent and s.parenttype = 'AMC Contract'
		where c.docstatus = 1 and c.status = 'Active' and s.status = 'Planned'
			and coalesce(s.service_visit, '') = '' and s.planned_date <= %s
		order by s.planned_date""",
		horizon,
		as_dict=True,
	)


def _create_visit(row):
	from service_desk_pro.utils.assignment import best_technician_for_visit

	asset = frappe.db.get_value(
		"Installed Asset", row.installed_asset, ["territory", "service_skill", "status"], as_dict=True
	)
	if not asset or asset.status == "Decommissioned":
		frappe.db.set_value("AMC Visit Schedule", row.name, "status", "Cancelled", update_modified=False)
		return
	day = max(getdate(row.planned_date), getdate(nowdate()))
	technician = best_technician_for_visit(asset.service_skill, asset.territory, day)
	if not technician:
		notify(
			users_with_role("Service Dispatcher"),
			_("No technician free for a preventive visit"),
			_("{0} ({1}) is due on {2} under {3}. Assign it by hand.").format(
				row.installed_asset, row.customer, frappe.format(row.planned_date, "Date"), row.contract
			),
			"AMC Contract",
			row.contract,
		)
		return
	visit = frappe.get_doc(
		{
			"doctype": "Service Visit",
			"visit_type": "Preventive",
			"amc_contract": row.contract,
			"amc_schedule_row": row.name,
			"customer": row.customer,
			"installed_asset": row.installed_asset,
			"technician": technician["name"],
			"scheduled_date": day,
		}
	)
	visit.flags.ignore_permissions = True
	visit.insert()
	user = frappe.db.get_value("Field Technician", technician["name"], "user")
	notify(
		[user],
		_("Preventive visit on {0}").format(frappe.format(day, "Date")),
		_("{0} for {1}.").format(row.installed_asset, row.customer),
		"Service Visit",
		visit.name,
	)


def mark_missed_visits():
	"""Visits still not started the day after they were due are marked Missed so the dispatcher can rebook them."""
	cutoff = add_days(nowdate(), -1)
	for visit in frappe.get_all(
		"Service Visit",
		filters={"docstatus": 0, "status": "Scheduled", "scheduled_date": ("<", cutoff)},
		fields=["name", "amc_schedule_row"],
	):
		_run_safely("missed visit", _mark_missed, visit)


def _mark_missed(visit):
	frappe.db.set_value("Service Visit", visit.name, "status", "Missed")
	if visit.amc_schedule_row:
		frappe.db.set_value(
			"AMC Visit Schedule", visit.amc_schedule_row, "status", "Missed", update_modified=False
		)


def raise_amc_invoices():
	if not setting("amc_item"):
		return
	horizon = add_days(nowdate(), setting_int("amc_invoice_days_before", 7))
	rows = frappe.db.sql(
		"""select b.name, b.parent from `tabAMC Billing Schedule` b
		join `tabAMC Contract` c on c.name = b.parent and b.parenttype = 'AMC Contract'
		where c.docstatus = 1 and c.status in ('Active', 'Renewed') and coalesce(b.sales_invoice, '') = '' and b.due_date <= %s""",
		horizon,
		as_dict=True,
	)
	for row in rows:
		_run_safely("AMC invoice", _invoice_row, row)


def _invoice_row(row):
	from service_desk_pro.utils.billing import create_amc_invoice

	create_amc_invoice(frappe.get_doc("AMC Contract", row.parent), row.name)


def send_renewal_reminders():
	"""Remind the customer and the service manager at the alert window, 7 days before and on the last day."""
	today = getdate(nowdate())
	alert = setting_int("renewal_alert_days", 30)
	manager = setting("service_manager_email")
	for c in frappe.get_all(
		"AMC Contract",
		filters={"docstatus": 1, "status": "Active", "renewed_by": ("is", "not set")},
		fields=["name", "customer", "customer_name", "end_date", "contract_value"],
	):
		days_left = date_diff(c.end_date, today)
		if days_left not in {alert, 7, 0}:
			continue
		_run_safely("renewal reminder", _remind_renewal, c, days_left, manager)


def _remind_renewal(contract, days_left, manager):
	primary = frappe.db.get_value("Customer", contract.customer, "customer_primary_contact")
	email = frappe.db.get_value("Contact", primary, "email_id") if primary else None
	send_email(
		[email, manager],
		_("Your maintenance contract {0} ends {1}").format(
			contract.name, _("today") if days_left == 0 else _("in {0} days").format(days_left)
		),
		"amc_renewal",
		{"contract": contract, "days_left": days_left, "portal_link": get_url("/my-equipment")},
		reference=("AMC Contract", contract.name),
	)
	notify(
		users_with_role("Service Manager"),
		_("AMC {0} ends in {1} days").format(contract.name, days_left),
		_("{0}: renew it from the contract.").format(contract.customer_name),
		"AMC Contract",
		contract.name,
	)


def auto_close_resolved_tickets():
	days = setting_int("auto_close_days", 3)
	if days <= 0:
		return
	cutoff = add_days(now_datetime(), -days)
	for name in frappe.get_all(
		"Service Ticket", filters={"status": "Resolved", "resolved_on": ("<", cutoff)}, pluck="name"
	):
		_run_safely("auto close", _close, name)


def _close(name):
	ticket = frappe.get_doc("Service Ticket", name)
	ticket.status = "Closed"
	ticket.flags.ignore_permissions = True
	ticket.save()
