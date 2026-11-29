"""SLA deadlines, live status and escalation for Service Tickets."""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime

from service_desk_pro.utils.calculations import (
	add_business_hours,
	business_hours_between,
	next_priority,
	pending_escalations,
	sla_state,
)
from service_desk_pro.utils.notify import notify, users_with_role
from service_desk_pro.utils.settings import get_business_schedule, setting, setting_float

CLOSED = ("Resolved", "Closed", "Cancelled")


def default_policy() -> str | None:
	return setting("default_sla_policy") or frappe.db.get_value(
		"Service SLA Policy", {"is_default": 1}, "name"
	)


def get_policy(name: str | None):
	return (
		frappe.get_cached_doc("Service SLA Policy", name)
		if name and frappe.db.exists("Service SLA Policy", name)
		else None
	)


def targets(policy, priority: str):
	for row in policy.priorities if policy else []:
		if row.priority == priority:
			return row
	return None


def schedule_for(policy):
	return get_business_schedule() if policy and policy.use_business_hours else None


def apply_deadlines(ticket):
	"""Set Respond By / Resolve By from the policy, the priority and time already spent on hold."""
	policy = get_policy(ticket.sla_policy)
	target = targets(policy, ticket.priority)
	if not target:
		ticket.response_by = ticket.resolution_by = None
		return
	schedule = schedule_for(policy)
	opened = get_datetime(ticket.opened_on or now_datetime())
	ticket.response_by = add_business_hours(opened, target.response_hours, schedule)
	ticket.resolution_by = add_business_hours(
		opened, flt(target.resolution_hours) + flt(ticket.paused_hours), schedule
	)


def pause(ticket, now=None):
	if not ticket.on_hold_since:
		ticket.on_hold_since = now or now_datetime()


def resume(ticket, now=None):
	"""Credit the time spent waiting on the customer and push the resolution deadline out by the same amount."""
	if not ticket.on_hold_since:
		return
	policy = get_policy(ticket.sla_policy)
	ticket.paused_hours = flt(ticket.paused_hours) + business_hours_between(
		ticket.on_hold_since, now or now_datetime(), schedule_for(policy)
	)
	ticket.on_hold_since = None
	apply_deadlines(ticket)


def current_paused_hours(ticket, policy, now) -> float:
	paused = flt(ticket.paused_hours)
	if ticket.on_hold_since:
		paused += business_hours_between(ticket.on_hold_since, now, schedule_for(policy))
	return paused


def refresh(ticket, now=None):
	"""Update SLA status, % used and the on-time flags. Returns True if anything changed."""
	now = get_datetime(now or now_datetime())
	before = (
		ticket.sla_status,
		flt(ticket.sla_used_percent),
		ticket.response_sla_met,
		ticket.resolution_sla_met,
	)
	policy = get_policy(ticket.sla_policy)
	target = targets(policy, ticket.priority)
	if not target or ticket.status == "Cancelled":
		return False
	status, percent = sla_state(
		now,
		ticket.opened_on,
		ticket.resolution_by,
		target.resolution_hours,
		current_paused_hours(ticket, policy, now),
		schedule_for(policy),
		setting_float("at_risk_percent", 75),
		resolved_on=ticket.resolved_on,
		on_hold=bool(ticket.on_hold_since) and not ticket.resolved_on,
	)
	ticket.sla_status, ticket.sla_used_percent = status, percent
	ticket.response_sla_met = int(
		bool(
			ticket.first_responded_on
			and ticket.response_by
			and get_datetime(ticket.first_responded_on) <= get_datetime(ticket.response_by)
		)
	)
	ticket.resolution_sla_met = int(status == "Met")
	return before != (
		ticket.sla_status,
		flt(ticket.sla_used_percent),
		ticket.response_sla_met,
		ticket.resolution_sla_met,
	)


def escalate(ticket, now=None) -> list:
	"""Fire every escalation level that is now due. The caller saves the ticket. Returns the levels fired."""
	policy = get_policy(ticket.sla_policy)
	if not policy or ticket.status in CLOSED or ticket.on_hold_since:
		return []
	levels = [lvl.as_dict() for lvl in policy.escalation_levels]
	fired = []
	for lvl in pending_escalations(levels, ticket.sla_used_percent, ticket.escalation_level):
		actions, recipients = [], set()
		tech_user, supervisor = (
			frappe.db.get_value("Field Technician", ticket.assigned_technician, ["user", "supervisor"])
			or (None, None)
			if ticket.assigned_technician
			else (None, None)
		)
		if lvl.notify_role:
			recipients.update(users_with_role(lvl.notify_role))
		if lvl.notify_user:
			recipients.add(lvl.notify_user)
		if lvl.notify_technician and tech_user:
			recipients.add(tech_user)
		if lvl.notify_supervisor and supervisor:
			recipients.add(supervisor)
		if lvl.raise_priority and ticket.priority != "Critical":
			old = ticket.priority
			ticket.priority = next_priority(ticket.priority)
			actions.append(_("Priority raised from {0} to {1}").format(_(old), _(ticket.priority)))
		if lvl.reassign:
			from service_desk_pro.utils.assignment import best_technician_for_ticket

			candidate = best_technician_for_ticket(
				ticket, exclude=[ticket.assigned_technician] if ticket.assigned_technician else []
			)
			if candidate:
				ticket.assigned_technician = candidate["name"]
				ticket.assignment_note = _("Escalation level {0}: {1}").format(lvl.level, candidate["reason"])
				actions.append(
					_("Reassigned to {0}").format(candidate.get("technician_name") or candidate["name"])
				)
			else:
				actions.append(_("No other technician available to take over"))
		if recipients:
			actions.append(_("Notified {0}").format(", ".join(sorted(recipients))))
		ticket.escalation_level = lvl.level
		ticket.append(
			"escalations",
			{
				"level": lvl.level,
				"escalated_on": now or now_datetime(),
				"percent_used": ticket.sla_used_percent,
				"action": "; ".join(actions) or _("Logged"),
			},
		)
		notify(
			recipients,
			_("Escalation L{0}: {1} ({2})").format(lvl.level, ticket.subject, ticket.name),
			_("{0}% of the resolution time is used ({1} priority, customer {2}). SLA status: {3}.").format(
				ticket.sla_used_percent,
				_(ticket.priority),
				ticket.customer_name or ticket.customer,
				_(ticket.sla_status),
			),
			"Service Ticket",
			ticket.name,
		)
		fired.append(lvl.level)
	return fired
