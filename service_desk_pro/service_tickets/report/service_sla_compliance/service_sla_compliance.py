# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_datetime, getdate, nowdate

GROUP_FIELDS = {
	"Priority": "priority",
	"Category": "category",
	"Technician": "technician_name",
	"Customer": "customer_name",
	"Territory": "territory",
	"SLA Policy": "sla_policy",
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -1))
	filters.to_date = getdate(filters.to_date or nowdate())
	group_by = filters.group_by if filters.group_by in GROUP_FIELDS else "Priority"
	rows = get_data(filters, GROUP_FIELDS[group_by])
	return get_columns(group_by), rows, None, get_chart(rows), get_summary(rows)


def get_columns(group_by):
	return [
		{"fieldname": "group", "label": _(group_by), "fieldtype": "Data", "width": 170},
		{"fieldname": "tickets", "label": _("Tickets"), "fieldtype": "Int", "width": 80},
		{"fieldname": "resolved", "label": _("Resolved"), "fieldtype": "Int", "width": 85},
		{"fieldname": "response_met", "label": _("Response On Time %"), "fieldtype": "Percent", "width": 140},
		{
			"fieldname": "resolution_met",
			"label": _("Resolved On Time %"),
			"fieldtype": "Percent",
			"width": 140,
		},
		{
			"fieldname": "avg_response",
			"label": _("Avg. First Response (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 165,
		},
		{
			"fieldname": "avg_resolution",
			"label": _("Avg. Resolution (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 140,
		},
		{"fieldname": "breached", "label": _("Breached"), "fieldtype": "Int", "width": 85},
		{"fieldname": "escalated", "label": _("Escalated"), "fieldtype": "Int", "width": 85},
		{"fieldname": "open_now", "label": _("Still Open"), "fieldtype": "Int", "width": 90},
	]


def _hours(start, end):
	return (get_datetime(end) - get_datetime(start)).total_seconds() / 3600 if start and end else None


def get_data(filters, field):
	conditions = {
		"opened_on": ("between", (filters.from_date, filters.to_date)),
		"status": ("!=", "Cancelled"),
	}
	for f in ("priority", "category", "customer", "territory"):
		if filters.get(f):
			conditions[f] = filters.get(f)
	tickets = frappe.get_all(
		"Service Ticket",
		filters=conditions,
		fields=[
			"name",
			field + " as grp",
			"status",
			"opened_on",
			"first_responded_on",
			"resolved_on",
			"response_sla_met",
			"resolution_sla_met",
			"sla_status",
			"escalation_level",
		],
		limit_page_length=0,
	)
	groups = {}
	for t in tickets:
		groups.setdefault(t.grp or _("Not Set"), []).append(t)
	rows = []
	for grp, items in sorted(groups.items()):
		responded = [t for t in items if t.first_responded_on]
		resolved = [t for t in items if t.resolved_on]
		resp_hours = [_hours(t.opened_on, t.first_responded_on) for t in responded]
		res_hours = [_hours(t.opened_on, t.resolved_on) for t in resolved]
		rows.append(
			{
				"group": grp,
				"tickets": len(items),
				"resolved": len(resolved),
				"response_met": flt(sum(1 for t in responded if t.response_sla_met) / len(responded) * 100, 1)
				if responded
				else None,
				"resolution_met": flt(
					sum(1 for t in resolved if t.resolution_sla_met) / len(resolved) * 100, 1
				)
				if resolved
				else None,
				"avg_response": flt(sum(resp_hours) / len(resp_hours), 1) if resp_hours else None,
				"avg_resolution": flt(sum(res_hours) / len(res_hours), 1) if res_hours else None,
				"breached": sum(1 for t in items if t.sla_status == "Breached"),
				"escalated": sum(1 for t in items if t.escalation_level),
				"open_now": sum(1 for t in items if t.status not in ("Resolved", "Closed")),
			}
		)
	return rows


def get_chart(rows):
	rows = [r for r in rows if r["resolution_met"] is not None][:20]
	if not rows:
		return None
	return {
		"data": {
			"labels": [r["group"] for r in rows],
			"datasets": [
				{"name": _("Response On Time %"), "values": [r["response_met"] or 0 for r in rows]},
				{"name": _("Resolved On Time %"), "values": [r["resolution_met"] or 0 for r in rows]},
			],
		},
		"type": "bar",
		"colors": ["#0ea5e9", "#16a34a"],
	}


def get_summary(rows):
	total = sum(r["tickets"] for r in rows)
	resolved = sum(r["resolved"] for r in rows)
	met = sum((r["resolution_met"] or 0) * r["resolved"] / 100 for r in rows)
	return [
		{"label": _("Tickets"), "value": total, "datatype": "Int", "indicator": "Blue"},
		{
			"label": _("Resolved On Time"),
			"value": flt(met / resolved * 100, 1) if resolved else 0,
			"datatype": "Percent",
			"indicator": "Green",
		},
		{
			"label": _("Breached"),
			"value": sum(r["breached"] for r in rows),
			"datatype": "Int",
			"indicator": "Red",
		},
		{
			"label": _("Escalated"),
			"value": sum(r["escalated"] for r in rows),
			"datatype": "Int",
			"indicator": "Orange",
		},
	]
