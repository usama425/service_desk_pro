"""Who pays for service on an installed asset: AMC contract, manufacturer warranty, or the customer."""

import frappe
from frappe.utils import getdate, nowdate

from service_desk_pro.utils.calculations import decide_coverage


def active_contract(installed_asset: str, on_date=None) -> dict | None:
	"""The submitted, non-cancelled AMC contract covering this asset on ``on_date``."""
	if not installed_asset:
		return None
	rows = frappe.db.sql(
		"""select c.name, c.contract_type, c.sla_policy, c.parts_discount_percent, c.end_date, c.checklist
		from `tabAMC Contract` c
		join `tabAMC Contract Asset` a on a.parent = c.name and a.parenttype = 'AMC Contract'
		where a.installed_asset = %(asset)s and c.docstatus = 1 and c.status != 'Cancelled'
			and c.start_date <= %(day)s and c.end_date >= %(day)s
		order by c.end_date desc limit 1""",
		{"asset": installed_asset, "day": getdate(on_date or nowdate())},
		as_dict=True,
	)
	return rows[0] if rows else None


def coverage_for(installed_asset: str | None, on_date=None) -> dict:
	"""decide_coverage() plus the contract details (name, SLA policy, parts discount, checklist)."""
	on_date = getdate(on_date or nowdate())
	contract = active_contract(installed_asset, on_date) if installed_asset else None
	warranty = (
		frappe.db.get_value("Installed Asset", installed_asset, "warranty_expiry")
		if installed_asset
		else None
	)
	result = decide_coverage(on_date, warranty, contract.contract_type if contract else None)
	result.update(
		{
			"amc_contract": contract.name if contract else None,
			"sla_policy": contract.sla_policy if contract else None,
			"parts_discount_percent": contract.parts_discount_percent if contract else 0,
			"checklist": contract.checklist if contract else None,
		}
	)
	return result


def refresh_asset(installed_asset: str):
	"""Recompute the coverage and service summary shown on the Installed Asset."""
	if not installed_asset or not frappe.db.exists("Installed Asset", installed_asset):
		return
	today = getdate(nowdate())
	cov = coverage_for(installed_asset, today)
	next_visit = frappe.db.sql(
		"""select min(s.planned_date) from `tabAMC Visit Schedule` s
		join `tabAMC Contract` c on c.name = s.parent and s.parenttype = 'AMC Contract'
		where s.installed_asset = %s and c.docstatus = 1 and s.status in ('Planned', 'Scheduled') and s.planned_date >= %s""",
		(installed_asset, today),
	)[0][0]
	last_service = frappe.db.sql(
		"""select max(scheduled_date) from `tabService Visit` where installed_asset = %s and docstatus = 1""",
		installed_asset,
	)[0][0]
	frappe.db.set_value(
		"Installed Asset",
		installed_asset,
		{
			"coverage": "AMC"
			if cov["coverage"] == "AMC"
			else ("Warranty" if cov["coverage"] == "Warranty" else "Not Covered"),
			"amc_contract": cov["amc_contract"],
			"amc_end_date": frappe.db.get_value("AMC Contract", cov["amc_contract"], "end_date")
			if cov["amc_contract"]
			else None,
			"next_preventive_date": next_visit,
			"last_service_date": last_service,
			"total_tickets": frappe.db.count("Service Ticket", {"installed_asset": installed_asset}),
		},
		update_modified=False,
	)
