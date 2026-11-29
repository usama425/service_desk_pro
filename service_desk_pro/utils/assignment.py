"""Pick the right technician: active, has the skill, covers the territory (ERPNext Territory tree), has capacity.

The pure ranking lives in calculations.rank_technicians; this module gathers the facts from the database.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, now_datetime

from service_desk_pro.utils.calculations import OPEN_STATUSES, is_eligible, rank_technicians
from service_desk_pro.utils.settings import setting, setting_int

TODO_PRIORITY = {"Low": "Low", "Medium": "Medium", "High": "High", "Critical": "High"}


def territory_ancestors(territory: str | None) -> list[str]:
	"""The territory and every parent above it (covering "North" covers "North > Lahore")."""
	if not territory:
		return []
	bounds = frappe.db.get_value("Territory", territory, ["lft", "rgt"])
	if not bounds or bounds[0] is None:
		return [territory]
	return frappe.get_all(
		"Territory", filters={"lft": ("<=", bounds[0]), "rgt": (">=", bounds[1])}, pluck="name"
	)


def load_technicians(territory: str | None = None, on_date=None, exclude=()) -> list[dict]:
	techs = frappe.get_all(
		"Field Technician",
		filters={"name": ("not in", list(exclude) or [""])},
		fields=[
			"name",
			"technician_name",
			"status",
			"user",
			"max_open_tickets",
			"max_daily_visits",
			"avg_rating",
			"last_assigned_on",
			"color",
		],
		order_by="name",
	)
	if not techs:
		return []
	names = [t.name for t in techs]
	skills, territories = {}, {}
	for row in frappe.get_all(
		"Technician Skill",
		filters={"parenttype": "Field Technician", "parent": ("in", names)},
		fields=["parent", "skill", "proficiency"],
	):
		skills.setdefault(row.parent, {})[row.skill] = row.proficiency or 1
	for row in frappe.get_all(
		"Technician Territory",
		filters={"parenttype": "Field Technician", "parent": ("in", names)},
		fields=["parent", "territory", "is_primary"],
	):
		territories.setdefault(row.parent, []).append(row)
	open_counts = dict(
		frappe.db.sql(
			"""select assigned_technician, count(*) from `tabService Ticket`
			where status in %(statuses)s and coalesce(assigned_technician, '') != '' group by assigned_technician""",
			{"statuses": OPEN_STATUSES},
		)
	)
	day_loads = {}
	if on_date:
		day_loads = dict(
			frappe.db.sql(
				"""select technician, count(*) from `tabService Visit`
				where scheduled_date = %s and docstatus < 2 and status not in ('Cancelled', 'Missed') group by technician""",
				getdate(on_date),
			)
		)
	ancestors = set(territory_ancestors(territory))
	default_max = setting_int("default_max_open_tickets", 8)
	result = []
	for t in techs:
		own = territories.get(t.name, [])
		covers = not territory or not own or any(r.territory in ancestors for r in own)
		result.append(
			{
				"name": t.name,
				"technician_name": t.technician_name,
				"user": t.user,
				"color": t.color,
				"active": t.status == "Active",
				"status": t.status,
				"skills": skills.get(t.name, {}),
				"covers": covers,
				"is_primary": any(r.is_primary and r.territory in ancestors for r in own),
				"open_count": open_counts.get(t.name, 0),
				"max_open": t.max_open_tickets or default_max,
				"day_load": day_loads.get(t.name, 0),
				"max_daily": t.max_daily_visits or 0,
				"rating": flt(t.avg_rating),
				"last_assigned_on": t.last_assigned_on,
			}
		)
	return result


def required_skill_for(category: str | None = None, installed_asset: str | None = None) -> str | None:
	skill = frappe.db.get_value("Ticket Category", category, "required_skill") if category else None
	if not skill and installed_asset:
		skill = frappe.db.get_value("Installed Asset", installed_asset, "service_skill")
	return skill


def best_technician_for_ticket(ticket, exclude=()) -> dict | None:
	ranked = rank_technicians(
		load_technicians(ticket.territory, exclude=exclude),
		required_skill_for(ticket.category, ticket.installed_asset),
		setting("assignment_strategy", "Best Match"),
	)
	return ranked[0] if ranked else None


def best_technician_for_visit(skill: str | None, territory: str | None, on_date) -> dict | None:
	ranked = rank_technicians(
		load_technicians(territory, on_date=on_date),
		skill,
		setting("assignment_strategy", "Best Match"),
		for_visit=True,
	)
	return ranked[0] if ranked else None


@frappe.whitelist()
def get_ticket_suggestions(ticket: str) -> dict:
	"""Ranked technicians for the dispatch board, plus the ones left out and why."""
	frappe.has_permission("Service Ticket", "write", ticket, throw=True)
	doc = frappe.get_doc("Service Ticket", ticket)
	skill = required_skill_for(doc.category, doc.installed_asset)
	techs = load_technicians(doc.territory)
	ranked = rank_technicians(techs, skill, setting("assignment_strategy", "Best Match"))
	ranked_names = {t["name"] for t in ranked}
	excluded = []
	for t in techs:
		if t["name"] not in ranked_names:
			excluded.append(
				{
					"name": t["name"],
					"technician_name": t["technician_name"],
					"reason": is_eligible(t, skill)[1],
				}
			)
	return {"required_skill": skill, "territory": doc.territory, "ranked": ranked, "excluded": excluded}


def _add_assignment(args: dict):
	"""Assign without a permission check: the ticket's own rules already decided who gets it. Current Frappe
	releases keep that option off the whitelisted ``add``, in ``_add``; earlier ones have it on ``add``."""
	from frappe.desk.form import assign_to

	getattr(assign_to, "_add", assign_to.add)(args, ignore_permissions=True)


def _remove_assignment(doctype: str, name: str, user: str):
	from frappe.desk.form import assign_to

	getattr(assign_to, "_remove", assign_to.remove)(doctype, name, user, ignore_permissions=True)


def sync_assignment(ticket, previous_technician: str | None):
	"""Move the ToDo from the previous technician to the new one, notify them and refresh both workloads."""
	from service_desk_pro.utils.notify import notify

	old_user = (
		frappe.db.get_value("Field Technician", previous_technician, "user") if previous_technician else None
	)
	new_user = (
		frappe.db.get_value("Field Technician", ticket.assigned_technician, "user")
		if ticket.assigned_technician
		else None
	)
	if old_user and old_user != new_user:
		try:
			_remove_assignment("Service Ticket", ticket.name, old_user)
		except Exception:
			frappe.log_error(title="ServiceDesk Pro: could not remove assignment")
	if new_user and new_user != old_user:
		if not frappe.db.exists(
			"ToDo",
			{
				"reference_type": "Service Ticket",
				"reference_name": ticket.name,
				"allocated_to": new_user,
				"status": "Open",
			},
		):
			_add_assignment(
				{
					"assign_to": [new_user],
					"doctype": "Service Ticket",
					"name": ticket.name,
					"description": ticket.subject,
					"priority": TODO_PRIORITY.get(ticket.priority, "Medium"),
				}
			)
		notify(
			[new_user],
			_("New ticket assigned: {0}").format(ticket.subject),
			_("{0} ({1} priority) for {2}. Resolve by {3}.").format(
				ticket.name,
				_(ticket.priority),
				ticket.customer_name or ticket.customer,
				frappe.format(ticket.resolution_by, "Datetime") if ticket.resolution_by else "-",
			),
			"Service Ticket",
			ticket.name,
		)
	if ticket.assigned_technician:
		frappe.db.set_value(
			"Field Technician",
			ticket.assigned_technician,
			"last_assigned_on",
			now_datetime(),
			update_modified=False,
		)
	for tech in {previous_technician, ticket.assigned_technician} - {None, ""}:
		update_technician_stats(tech)


def update_technician_stats(technician: str):
	if not technician or not frappe.db.exists("Field Technician", technician):
		return
	open_count = frappe.db.count(
		"Service Ticket", {"assigned_technician": technician, "status": ("in", OPEN_STATUSES)}
	)
	resolved = frappe.get_all(
		"Service Ticket",
		filters={
			"assigned_technician": technician,
			"status": ("in", ("Resolved", "Closed")),
			"resolved_on": ("is", "set"),
		},
		fields=["opened_on", "resolved_on", "first_time_fix", "visit_count"],
		order_by="resolved_on desc",
		limit=500,
	)
	hours = [
		(get_datetime(r.resolved_on) - get_datetime(r.opened_on)).total_seconds() / 3600
		for r in resolved
		if r.opened_on
	]
	with_visits = [r for r in resolved if r.visit_count]
	feedback = frappe.db.sql(
		"select count(*), avg(rating) from `tabService Feedback` where technician = %s", technician
	)[0]
	frappe.db.set_value(
		"Field Technician",
		technician,
		{
			"open_tickets": open_count,
			"resolved_tickets": frappe.db.count(
				"Service Ticket",
				{"assigned_technician": technician, "status": ("in", ("Resolved", "Closed"))},
			),
			"avg_resolution_hours": flt(sum(hours) / len(hours), 1) if hours else 0,
			"first_time_fix_rate": flt(
				sum(1 for r in with_visits if r.first_time_fix) / len(with_visits) * 100, 1
			)
			if with_visits
			else 0,
			"feedback_count": feedback[0] or 0,
			# Rating fields store 0-1; show it out of 5
			"avg_rating": flt(flt(feedback[1]) * 5, 2),
		},
		update_modified=False,
	)
