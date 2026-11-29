# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, get_datetime, getdate, nowdate

GROUPS = {
	"Category": "category",
	"Equipment Model": "item_name",
	"Customer": "customer_name",
	"Root Cause": "root_cause",
	"Territory": "territory",
}
REPEAT_WINDOW_DAYS = 30


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -3))
	filters.to_date = getdate(filters.to_date or nowdate())
	group_by = filters.group_by if filters.group_by in GROUPS else "Category"
	rows = get_data(filters, GROUPS[group_by])
	chart = (
		{
			"data": {
				"labels": [r["group"] for r in rows[:15]],
				"datasets": [{"name": _("Tickets"), "values": [r["tickets"] for r in rows[:15]]}],
			},
			"type": "bar",
			"colors": ["#0f766e"],
		}
		if rows
		else None
	)
	return get_columns(group_by), rows, None, chart


def get_columns(group_by):
	return [
		{"fieldname": "group", "label": _(group_by), "fieldtype": "Data", "width": 190},
		{"fieldname": "tickets", "label": _("Tickets"), "fieldtype": "Int", "width": 80},
		{"fieldname": "repeat", "label": _("Repeat Failures"), "fieldtype": "Int", "width": 120},
		{"fieldname": "repeat_rate", "label": _("Repeat %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "mttr", "label": _("MTTR (h)"), "fieldtype": "Float", "precision": 1, "width": 90},
		{"fieldname": "mtbf", "label": _("MTBF (days)"), "fieldtype": "Float", "precision": 0, "width": 100},
		{"fieldname": "first_time_fix", "label": _("First-Time Fix %"), "fieldtype": "Percent", "width": 125},
		{"fieldname": "chargeable", "label": _("Chargeable %"), "fieldtype": "Percent", "width": 110},
		{
			"fieldname": "avg_rating",
			"label": _("Avg. Rating"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 95,
		},
	]


def get_data(filters, field):
	tickets = frappe.get_all(
		"Service Ticket",
		filters={
			"opened_on": ("between", (filters.from_date, filters.to_date)),
			"status": ("!=", "Cancelled"),
		},
		fields=[
			"name",
			field + " as grp",
			"installed_asset",
			"opened_on",
			"resolved_on",
			"first_time_fix",
			"visit_count",
			"coverage",
			"feedback_rating",
		],
		order_by="opened_on asc",
		limit_page_length=0,
	)
	# previous ticket per asset (including ones before the period) to spot repeat failures and time between failures
	assets = list({t.installed_asset for t in tickets if t.installed_asset})
	history = {}
	if assets:
		for row in frappe.get_all(
			"Service Ticket",
			filters={
				"installed_asset": ("in", assets),
				"status": ("!=", "Cancelled"),
				"opened_on": ("<=", add_days(filters.to_date, 1)),
			},
			fields=["name", "installed_asset", "opened_on"],
			order_by="opened_on asc",
			limit_page_length=0,
		):
			history.setdefault(row.installed_asset, []).append(row)
	groups = {}
	for t in tickets:
		previous = None
		for h in history.get(t.installed_asset, []):
			if h.name == t.name:
				break
			previous = h
		t.gap_days = date_diff(t.opened_on, previous.opened_on) if previous else None
		groups.setdefault(t.grp or _("Not Set"), []).append(t)
	rows = []
	for grp, items in groups.items():
		resolved = [t for t in items if t.resolved_on]
		repair_hours = [
			(get_datetime(t.resolved_on) - get_datetime(t.opened_on)).total_seconds() / 3600 for t in resolved
		]
		gaps = [t.gap_days for t in items if t.gap_days is not None]
		repeat = sum(1 for g in gaps if g <= REPEAT_WINDOW_DAYS)
		visited = [t for t in resolved if t.visit_count]
		rated = [t.feedback_rating for t in items if t.feedback_rating]
		rows.append(
			{
				"group": grp,
				"tickets": len(items),
				"repeat": repeat,
				"repeat_rate": flt(repeat / len(items) * 100, 1),
				"mttr": flt(sum(repair_hours) / len(repair_hours), 1) if repair_hours else None,
				"mtbf": flt(sum(gaps) / len(gaps), 0) if gaps else None,
				"first_time_fix": flt(sum(1 for t in visited if t.first_time_fix) / len(visited) * 100, 1)
				if visited
				else None,
				"chargeable": flt(sum(1 for t in items if t.coverage == "Chargeable") / len(items) * 100, 1),
				"avg_rating": flt(sum(rated) / len(rated) * 5, 1) if rated else None,
			}
		)
	rows.sort(key=lambda r: r["tickets"], reverse=True)
	return rows
