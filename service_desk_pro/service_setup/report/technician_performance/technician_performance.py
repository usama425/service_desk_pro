# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_datetime, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -1))
	filters.to_date = getdate(filters.to_date or nowdate())
	rows = get_data(filters)
	chart = (
		{
			"data": {
				"labels": [r["technician_name"] for r in rows[:20]],
				"datasets": [
					{"name": _("Resolved"), "values": [r["resolved"] for r in rows[:20]]},
					{"name": _("Visits"), "values": [r["visits"] for r in rows[:20]]},
				],
			},
			"type": "bar",
			"colors": ["#16a34a", "#0ea5e9"],
		}
		if rows
		else None
	)
	return get_columns(), rows, None, chart


def get_columns():
	return [
		{
			"fieldname": "technician",
			"label": _("Technician"),
			"fieldtype": "Link",
			"options": "Field Technician",
			"width": 110,
		},
		{"fieldname": "technician_name", "label": _("Name"), "fieldtype": "Data", "width": 150},
		{"fieldname": "assigned", "label": _("Assigned"), "fieldtype": "Int", "width": 85},
		{"fieldname": "resolved", "label": _("Resolved"), "fieldtype": "Int", "width": 85},
		{"fieldname": "sla_met", "label": _("On Time %"), "fieldtype": "Percent", "width": 95},
		{
			"fieldname": "avg_resolution",
			"label": _("Avg. Resolution (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 140,
		},
		{"fieldname": "first_time_fix", "label": _("First-Time Fix %"), "fieldtype": "Percent", "width": 125},
		{"fieldname": "visits", "label": _("Visits Done"), "fieldtype": "Int", "width": 95},
		{
			"fieldname": "hours_on_site",
			"label": _("Hours on Site"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 110,
		},
		{"fieldname": "rating", "label": _("Avg. Rating"), "fieldtype": "Float", "precision": 1, "width": 95},
		{"fieldname": "revenue", "label": _("Billed"), "fieldtype": "Currency", "width": 110},
	]


def get_data(filters):
	rows = []
	techs = frappe.get_all(
		"Field Technician",
		filters={"status": ("!=", "Inactive")},
		fields=["name", "technician_name"],
		order_by="technician_name",
	)
	for t in techs:
		assigned = frappe.db.count(
			"Service Ticket",
			{"assigned_technician": t.name, "opened_on": ("between", (filters.from_date, filters.to_date))},
		)
		resolved = frappe.get_all(
			"Service Ticket",
			filters={
				"assigned_technician": t.name,
				"resolved_on": ("between", (filters.from_date, filters.to_date)),
			},
			fields=["opened_on", "resolved_on", "resolution_sla_met", "first_time_fix", "visit_count"],
			limit_page_length=0,
		)
		visits = frappe.db.sql(
			"""select count(*), coalesce(sum(duration_hours), 0) from `tabService Visit`
			where technician = %s and docstatus = 1 and scheduled_date between %s and %s""",
			(t.name, filters.from_date, filters.to_date),
		)[0]
		rating = frappe.db.sql(
			"""select avg(rating) from `tabService Feedback` where technician = %s and date(submitted_on) between %s and %s""",
			(t.name, filters.from_date, filters.to_date),
		)[0][0]
		revenue = frappe.db.sql(
			"""select coalesce(sum(si.base_net_total), 0) from `tabSales Invoice` si
			join `tabService Visit` v on v.name = si.service_visit
			where v.technician = %s and si.docstatus = 1 and si.posting_date between %s and %s""",
			(t.name, filters.from_date, filters.to_date),
		)[0][0]
		if not (assigned or resolved or visits[0]) and not filters.show_idle:
			continue
		hours = [
			(get_datetime(r.resolved_on) - get_datetime(r.opened_on)).total_seconds() / 3600
			for r in resolved
			if r.opened_on
		]
		visited = [r for r in resolved if r.visit_count]
		rows.append(
			{
				"technician": t.name,
				"technician_name": t.technician_name,
				"assigned": assigned,
				"resolved": len(resolved),
				"sla_met": flt(sum(1 for r in resolved if r.resolution_sla_met) / len(resolved) * 100, 1)
				if resolved
				else None,
				"avg_resolution": flt(sum(hours) / len(hours), 1) if hours else None,
				"first_time_fix": flt(sum(1 for r in visited if r.first_time_fix) / len(visited) * 100, 1)
				if visited
				else None,
				"visits": visits[0],
				"hours_on_site": flt(visits[1], 1),
				"rating": flt(flt(rating) * 5, 1) if rating else None,
				"revenue": flt(revenue),
			}
		)
	rows.sort(key=lambda r: r["resolved"], reverse=True)
	return rows
