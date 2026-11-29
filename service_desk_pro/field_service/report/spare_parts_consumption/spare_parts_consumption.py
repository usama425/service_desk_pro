# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -1))
	filters.to_date = getdate(filters.to_date or nowdate())
	conditions = ["v.docstatus = 1", "v.scheduled_date between %(from_date)s and %(to_date)s"]
	values = {"from_date": filters.from_date, "to_date": filters.to_date}
	if filters.technician:
		conditions.append("v.technician = %(technician)s")
		values["technician"] = filters.technician
	if filters.item_code:
		conditions.append("p.item_code = %(item_code)s")
		values["item_code"] = filters.item_code
	rows = frappe.db.sql(
		f"""select p.item_code, max(p.item_name) as item_name, sum(p.qty) as qty,
			sum(case when p.is_chargeable = 1 then p.qty else 0 end) as chargeable_qty,
			sum(case when p.is_chargeable = 1 then 0 else p.qty end) as covered_qty,
			sum(p.amount) as billed, count(distinct v.name) as visits
		from `tabService Visit Spare Part` p
		join `tabService Visit` v on v.name = p.parent and p.parenttype = 'Service Visit'
		where {" and ".join(conditions)}
		group by p.item_code order by qty desc""",
		values,
		as_dict=True,
	)
	# stock value issued (valuation) from the Stock Entries created by those visits
	cost_conditions = ["v.docstatus = 1", "v.scheduled_date between %(from_date)s and %(to_date)s"]
	if filters.technician:
		cost_conditions.append("v.technician = %(technician)s")
	if filters.item_code:
		cost_conditions.append("d.item_code = %(item_code)s")
	costs = {
		r.item_code: flt(r.cost)
		for r in frappe.db.sql(
			f"""select d.item_code, sum(d.amount) as cost
			from `tabStock Entry Detail` d
			join `tabStock Entry` se on se.name = d.parent and se.docstatus = 1
			join `tabService Visit` v on v.stock_entry = se.name
			where {" and ".join(cost_conditions)} group by d.item_code""",
			values,
			as_dict=True,
		)
	}
	for r in rows:
		r.stock_value = costs.get(r.item_code, 0.0)
		r.margin = flt(r.billed) - (r.stock_value * flt(r.chargeable_qty) / flt(r.qty) if flt(r.qty) else 0)
	chart = (
		{
			"data": {
				"labels": [r.item_name or r.item_code for r in rows[:15]],
				"datasets": [
					{"name": _("Covered"), "values": [flt(r.covered_qty) for r in rows[:15]]},
					{"name": _("Chargeable"), "values": [flt(r.chargeable_qty) for r in rows[:15]]},
				],
			},
			"type": "bar",
			"barOptions": {"stacked": 1},
			"colors": ["#16a34a", "#ea580c"],
		}
		if rows
		else None
	)
	summary = [
		{
			"label": _("Stock Value Issued"),
			"value": sum(r.stock_value for r in rows),
			"datatype": "Currency",
			"indicator": "Red",
		},
		{
			"label": _("Billed to Customers"),
			"value": sum(flt(r.billed) for r in rows),
			"datatype": "Currency",
			"indicator": "Green",
		},
	]
	return get_columns(), rows, None, chart, summary


def get_columns():
	return [
		{
			"fieldname": "item_code",
			"label": _("Spare Part"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 140,
		},
		{"fieldname": "item_name", "label": _("Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "qty", "label": _("Qty Used"), "fieldtype": "Float", "width": 90},
		{"fieldname": "covered_qty", "label": _("Covered"), "fieldtype": "Float", "width": 85},
		{"fieldname": "chargeable_qty", "label": _("Chargeable"), "fieldtype": "Float", "width": 95},
		{"fieldname": "visits", "label": _("Visits"), "fieldtype": "Int", "width": 70},
		{"fieldname": "stock_value", "label": _("Stock Value"), "fieldtype": "Currency", "width": 115},
		{"fieldname": "billed", "label": _("Billed"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "margin", "label": _("Margin on Billed Parts"), "fieldtype": "Currency", "width": 150},
	]
