# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, add_months, date_diff, flt, getdate, nowdate

from service_desk_pro.utils.calculations import billing_plan, months_covered, visit_dates
from service_desk_pro.utils.coverage import refresh_asset
from service_desk_pro.utils.settings import setting


class AMCContract(Document):
	def validate(self):
		start, end = getdate(self.start_date), getdate(self.end_date)
		if end <= start:
			frappe.throw(_("End Date must be after Start Date."))
		if flt(self.contract_value) <= 0:
			frappe.throw(_("Contract Value must be greater than zero."))
		if not 0 <= flt(self.parts_discount_percent) <= 100:
			frappe.throw(_("Parts discount must be between 0 and 100%."))
		self.company = self.company or setting("company")
		self.sla_policy = self.sla_policy or setting("default_sla_policy")
		self.validate_assets()
		if self.docstatus == 0:
			if not self.visit_schedule:
				self.build_visit_schedule()
			if not self.billing_schedule:
				self.build_billing_schedule()
			self.validate_plans()
			self.status = "Draft"

	def validate_assets(self):
		seen = set()
		for row in self.assets:
			if row.installed_asset in seen:
				frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, row.installed_asset))
			seen.add(row.installed_asset)
			asset = frappe.db.get_value(
				"Installed Asset", row.installed_asset, ["customer", "status"], as_dict=True
			)
			if asset.customer != self.customer:
				frappe.throw(
					_("Row {0}: asset {1} belongs to another customer.").format(row.idx, row.installed_asset)
				)
			if asset.status == "Decommissioned":
				frappe.throw(_("Row {0}: asset {1} is decommissioned.").format(row.idx, row.installed_asset))
			overlap = frappe.db.sql(
				"""select c.name from `tabAMC Contract` c
				join `tabAMC Contract Asset` a on a.parent = c.name and a.parenttype = 'AMC Contract'
				where a.installed_asset = %(asset)s and c.docstatus = 1 and c.status != 'Cancelled' and c.name != %(name)s
					and c.start_date <= %(end)s and c.end_date >= %(start)s limit 1""",
				{
					"asset": row.installed_asset,
					"name": self.name or "",
					"start": self.start_date,
					"end": self.end_date,
				},
			)
			if overlap:
				frappe.throw(
					_("Row {0}: {1} is already covered by contract {2} for part of this period.").format(
						row.idx, row.installed_asset, overlap[0][0]
					)
				)

	def build_visit_schedule(self):
		self.set("visit_schedule", [])
		dates = visit_dates(self.start_date, self.end_date, self.visit_frequency)
		for day in dates:
			for row in self.assets:
				self.append(
					"visit_schedule",
					{"planned_date": day, "installed_asset": row.installed_asset, "status": "Planned"},
				)

	def build_billing_schedule(self):
		self.set("billing_schedule", [])
		plan = billing_plan(self.start_date, self.end_date, self.contract_value, self.billing_frequency)
		for k, (due, amount) in enumerate(plan, start=1):
			self.append(
				"billing_schedule",
				{
					"due_date": due,
					"amount": amount,
					"description": _("AMC instalment {0} of {1}").format(k, len(plan))
					if len(plan) > 1
					else _("Annual maintenance contract"),
				},
			)

	def validate_plans(self):
		start, end = getdate(self.start_date), getdate(self.end_date)
		covered = {r.installed_asset for r in self.assets}
		for row in self.visit_schedule:
			if not start <= getdate(row.planned_date) <= end:
				frappe.throw(
					_("Visit plan row {0}: the date is outside the contract period.").format(row.idx)
				)
			if row.installed_asset not in covered:
				frappe.throw(
					_("Visit plan row {0}: {1} is not one of the covered assets.").format(
						row.idx, row.installed_asset
					)
				)
		billed = sum(flt(r.amount) for r in self.billing_schedule)
		if abs(billed - flt(self.contract_value)) > 0.05:
			frappe.throw(
				_(
					"The billing plan adds up to {0} but the contract value is {1}. Use <b>Regenerate Plans</b> or fix the amounts."
				).format(frappe.format(billed, "Currency"), frappe.format(self.contract_value, "Currency"))
			)

	def before_submit(self):
		if getdate(self.end_date) < getdate(nowdate()):
			frappe.throw(_("This contract has already ended."))
		self.status = "Active"

	def on_submit(self):
		for row in self.assets:
			refresh_asset(row.installed_asset)
		if self.renewed_from:
			frappe.db.set_value(
				"AMC Contract", self.renewed_from, {"renewed_by": self.name, "status": "Renewed"}
			)

	def before_cancel(self):
		invoices = frappe.get_all(
			"Sales Invoice", filters={"amc_contract": self.name, "docstatus": 1}, pluck="name"
		)
		if invoices:
			frappe.throw(_("Cancel the contract's invoices first: {0}").format(", ".join(invoices)))
		# draft invoices and draft visits still point here; they are removed in on_cancel
		self.ignore_linked_doctypes = ("Sales Invoice", "Service Visit", "Installed Asset")

	def on_cancel(self):
		self.db_set("status", "Cancelled")
		for name in frappe.get_all(
			"Sales Invoice", filters={"amc_contract": self.name, "docstatus": 0}, pluck="name"
		):
			frappe.delete_doc("Sales Invoice", name, ignore_permissions=True)
		for visit in frappe.get_all(
			"Service Visit",
			filters={"amc_contract": self.name, "docstatus": 0, "status": ("in", ("Scheduled", "Missed"))},
			pluck="name",
		):
			frappe.delete_doc("Service Visit", visit, ignore_permissions=True)
		frappe.db.sql(
			"""update `tabAMC Visit Schedule` set status = 'Cancelled'
			where parent = %s and parenttype = 'AMC Contract' and status in ('Planned', 'Scheduled', 'Missed')""",
			self.name,
		)
		if (
			self.renewed_from
			and frappe.db.get_value("AMC Contract", self.renewed_from, "renewed_by") == self.name
		):
			old_end = frappe.db.get_value("AMC Contract", self.renewed_from, "end_date")
			frappe.db.set_value(
				"AMC Contract",
				self.renewed_from,
				{
					"renewed_by": None,
					"status": "Expired" if getdate(old_end) < getdate(nowdate()) else "Active",
				},
			)
		for row in self.assets:
			refresh_asset(row.installed_asset)

	# ------------------------------------------------------------ buttons
	@frappe.whitelist()
	def regenerate_plans(self):
		if self.docstatus != 0:
			frappe.throw(_("Plans can only be regenerated on a draft contract."))
		self.build_visit_schedule()
		self.build_billing_schedule()
		return self.as_dict()

	@frappe.whitelist()
	def create_invoice(self, row_name: str):
		frappe.has_permission("Sales Invoice", "create", throw=True)
		if self.docstatus != 1 or self.status == "Cancelled":
			frappe.throw(_("Only active contracts can be invoiced."))
		from service_desk_pro.utils.billing import create_amc_invoice

		return create_amc_invoice(self, row_name)

	@frappe.whitelist()
	def make_renewal(self):
		frappe.has_permission("AMC Contract", "create", throw=True)
		if self.renewed_by:
			frappe.throw(_("Already renewed by {0}.").format(self.renewed_by))
		length_months = max(months_covered(self.start_date, self.end_date), 1)
		start = add_days(self.end_date, 1)
		return {
			"customer": self.customer,
			"contract_type": self.contract_type,
			"start_date": start,
			"end_date": add_days(add_months(start, length_months), -1),
			"company": self.company,
			"sla_policy": self.sla_policy,
			"checklist": self.checklist,
			"contract_value": self.contract_value,
			"billing_frequency": self.billing_frequency,
			"visit_frequency": self.visit_frequency,
			"parts_discount_percent": self.parts_discount_percent,
			"terms": self.terms,
			"renewed_from": self.name,
			"assets": [{"installed_asset": r.installed_asset} for r in self.assets],
		}

	@frappe.whitelist()
	def get_summary(self):
		outstanding = frappe.db.sql(
			"select coalesce(sum(outstanding_amount), 0) from `tabSales Invoice` where amc_contract = %s and docstatus = 1",
			self.name,
		)[0][0]
		visits = {r.status: 0 for r in self.visit_schedule}
		for r in self.visit_schedule:
			visits[r.status] = visits.get(r.status, 0) + 1
		upcoming = [
			r.planned_date
			for r in self.visit_schedule
			if r.status in ("Planned", "Scheduled") and getdate(r.planned_date) >= getdate(nowdate())
		]
		return {
			"visits": visits,
			"next_visit": min(upcoming) if upcoming else None,
			"billed": self.total_billed,
			"outstanding": flt(outstanding),
			"uninvoiced": sum(flt(r.amount) for r in self.billing_schedule if not r.sales_invoice),
			"days_left": date_diff(self.end_date, nowdate()),
		}
