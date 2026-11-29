# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

from service_desk_pro.utils.settings import setting_float


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -12))
	filters.to_date = getdate(filters.to_date or nowdate())
	rows = get_data(filters)
	chart = (
		{
			"data": {
				"labels": [r["name"] for r in rows[:20]],
				"datasets": [
					{"name": _("Invoiced"), "values": [r["billed"] for r in rows[:20]]},
					{"name": _("Cost"), "values": [r["total_cost"] for r in rows[:20]]},
				],
			},
			"type": "bar",
			"colors": ["#16a34a", "#dc2626"],
			"fieldtype": "Currency",
		}
		if rows
		else None
	)
	billed = sum(r["billed"] for r in rows)
	cost = sum(r["total_cost"] for r in rows)
	summary = [
		{"label": _("Invoiced"), "value": billed, "datatype": "Currency", "indicator": "Green"},
		{"label": _("Cost to Serve"), "value": cost, "datatype": "Currency", "indicator": "Red"},
		{
			"label": _("Margin"),
			"value": flt((billed - cost) / billed * 100, 1) if billed else 0,
			"datatype": "Percent",
			"indicator": "Blue",
		},
	]
	return get_columns(), rows, None, chart, summary


def get_columns():
	return [
		{
			"fieldname": "name",
			"label": _("Contract"),
			"fieldtype": "Link",
			"options": "AMC Contract",
			"width": 130,
		},
		{"fieldname": "customer_name", "label": _("Customer"), "fieldtype": "Data", "width": 170},
		{"fieldname": "contract_type", "label": _("Type"), "fieldtype": "Data", "width": 115},
		{"fieldname": "contract_value", "label": _("Value"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "billed", "label": _("Invoiced"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "visits", "label": _("Visits"), "fieldtype": "Int", "width": 70},
		{"fieldname": "tickets", "label": _("Breakdowns"), "fieldtype": "Int", "width": 95},
		{"fieldname": "parts_cost", "label": _("Covered Parts Cost"), "fieldtype": "Currency", "width": 135},
		{"fieldname": "labour_cost", "label": _("Labour Cost"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "total_cost", "label": _("Total Cost"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "margin", "label": _("Margin"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "margin_percent", "label": _("Margin %"), "fieldtype": "Percent", "width": 90},
	]


def get_data(filters):
	labour_rate = setting_float("labour_cost_per_hour")
	conditions = {
		"docstatus": 1,
		"status": ("!=", "Cancelled"),
		"start_date": ("<=", filters.to_date),
		"end_date": (">=", filters.from_date),
	}
	if filters.customer:
		conditions["customer"] = filters.customer
	rows = []
	for c in frappe.get_all(
		"AMC Contract",
		filters=conditions,
		fields=["name", "customer_name", "contract_type", "contract_value", "total_billed"],
		order_by="name",
	):
		# visits done under the contract: preventive visits, and breakdown visits whose ticket was covered by it
		visits = frappe.db.sql(
			"""select v.name, v.duration_hours, v.labour_hours, v.stock_entry from `tabService Visit` v
			left join `tabService Ticket` t on t.name = v.service_ticket
			where v.docstatus = 1 and (v.amc_contract = %(c)s or t.amc_contract = %(c)s)""",
			{"c": c.name},
			as_dict=True,
		)
		stock_entries = [v.stock_entry for v in visits if v.stock_entry]
		parts_cost = (
			flt(
				frappe.db.sql(
					"select coalesce(sum(total_outgoing_value), 0) from `tabStock Entry` where name in %(names)s and docstatus = 1",
					{"names": tuple(stock_entries)},
				)[0][0]
			)
			if stock_entries
			else 0.0
		)
		hours = sum(flt(v.labour_hours) or flt(v.duration_hours) for v in visits)
		labour_cost = flt(hours * labour_rate)
		billed = flt(c.total_billed)
		total = parts_cost + labour_cost
		rows.append(
			{
				**c,
				"billed": billed,
				"visits": len(visits),
				"tickets": frappe.db.count("Service Ticket", {"amc_contract": c.name}),
				"parts_cost": parts_cost,
				"labour_cost": labour_cost,
				"total_cost": total,
				"margin": billed - total,
				"margin_percent": flt((billed - total) / billed * 100, 1) if billed else None,
			}
		)
	rows.sort(key=lambda r: r["margin"])
	return rows
