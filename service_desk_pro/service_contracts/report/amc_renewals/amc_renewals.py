# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	today = getdate(nowdate())
	horizon = add_days(today, cint(filters.within_days or 60))
	since = add_days(today, -cint(filters.expired_days or 30))
	contracts = frappe.get_all(
		"AMC Contract",
		filters={"docstatus": 1, "status": ("!=", "Cancelled"), "end_date": ("between", (since, horizon))},
		fields=[
			"name",
			"customer",
			"customer_name",
			"contract_type",
			"start_date",
			"end_date",
			"contract_value",
			"total_billed",
			"renewed_by",
			"status",
		],
		order_by="end_date asc",
	)
	rows = []
	for c in contracts:
		if filters.not_renewed and c.renewed_by:
			continue
		visits = frappe.db.sql(
			"""select count(*), sum(case when status = 'Completed' then 1 else 0 end) from `tabAMC Visit Schedule`
			where parent = %s and parenttype = 'AMC Contract' and status != 'Cancelled'""",
			c.name,
		)[0]
		outstanding = frappe.db.sql(
			"select coalesce(sum(outstanding_amount), 0) from `tabSales Invoice` where amc_contract = %s and docstatus = 1",
			c.name,
		)[0][0]
		contact = frappe.db.get_value("Customer", c.customer, "customer_primary_contact")
		rows.append(
			{
				**c,
				"days_left": date_diff(c.end_date, today),
				"assets": frappe.db.count(
					"AMC Contract Asset", {"parent": c.name, "parenttype": "AMC Contract"}
				),
				"visits_done": f"{cint(visits[1])} / {cint(visits[0])}",
				"outstanding": flt(outstanding),
				"renewal": _("Renewed ({0})").format(c.renewed_by)
				if c.renewed_by
				else (_("Expired") if c.status == "Expired" else _("Due")),
				"contact": frappe.db.get_value("Contact", contact, "email_id") if contact else None,
			}
		)
	summary = [
		{"label": _("Contracts"), "value": len(rows), "datatype": "Int", "indicator": "Blue"},
		{
			"label": _("Value Up for Renewal"),
			"value": sum(flt(r["contract_value"]) for r in rows if not r["renewed_by"]),
			"datatype": "Currency",
			"indicator": "Orange",
		},
		{
			"label": _("Already Renewed"),
			"value": sum(1 for r in rows if r["renewed_by"]),
			"datatype": "Int",
			"indicator": "Green",
		},
	]
	return get_columns(), rows, None, None, summary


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
		{"fieldname": "end_date", "label": _("Ends"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days_left", "label": _("Days Left"), "fieldtype": "Int", "width": 85},
		{"fieldname": "contract_value", "label": _("Value"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "assets", "label": _("Assets"), "fieldtype": "Int", "width": 70},
		{"fieldname": "visits_done", "label": _("Visits Done"), "fieldtype": "Data", "width": 95},
		{"fieldname": "outstanding", "label": _("Unpaid"), "fieldtype": "Currency", "width": 105},
		{"fieldname": "renewal", "label": _("Renewal"), "fieldtype": "Data", "width": 160},
		{"fieldname": "contact", "label": _("Contact Email"), "fieldtype": "Data", "width": 180},
	]
