# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, getdate, now_datetime, nowdate, strip_html

from service_desk_pro.service_setup.doctype.service_checklist.service_checklist import checklist_rows
from service_desk_pro.utils.assignment import update_technician_stats
from service_desk_pro.utils.billing import create_visit_invoice, selling_rate
from service_desk_pro.utils.calculations import decide_coverage, discounted
from service_desk_pro.utils.coverage import coverage_for, refresh_asset
from service_desk_pro.utils.settings import setting_float
from service_desk_pro.utils.stock import (
	cancel_stock_entry,
	default_warehouse,
	issue_spare_parts,
	validate_spare_parts,
)


class ServiceVisit(Document):
	def validate(self):
		self.set_party_details()
		if self.is_new():
			self.status = "Scheduled"
			self.fill_checklist()
		if (self.is_new() or self.has_value_changed("technician")) and frappe.db.get_value(
			"Field Technician", self.technician, "status"
		) != "Active":
			frappe.throw(_("Technician {0} is not active.").format(self.technician))
		self.apply_coverage_and_charges()

	def set_party_details(self):
		if self.service_ticket:
			ticket = frappe.db.get_value(
				"Service Ticket",
				self.service_ticket,
				["customer", "installed_asset", "assigned_technician", "status"],
				as_dict=True,
			)
			if self.is_new() and ticket.status in ("Closed", "Cancelled"):
				frappe.throw(_("Ticket {0} is {1}.").format(self.service_ticket, _(ticket.status)))
			self.customer = self.customer or ticket.customer
			self.installed_asset = self.installed_asset or ticket.installed_asset
			self.technician = self.technician or ticket.assigned_technician
			if self.customer != ticket.customer:
				frappe.throw(_("Ticket {0} belongs to another customer.").format(self.service_ticket))
		if self.installed_asset:
			asset_customer = frappe.db.get_value("Installed Asset", self.installed_asset, "customer")
			self.customer = self.customer or asset_customer
			if asset_customer != self.customer:
				frappe.throw(
					_("Installed Asset {0} belongs to another customer.").format(self.installed_asset)
				)
		if not self.customer:
			frappe.throw(_("Select the customer (or a ticket or asset)."))
		if not self.technician:
			frappe.throw(_("Select the technician."))

	def fill_checklist(self):
		if self.checklist:
			return
		source = None
		if self.service_ticket:
			category = frappe.db.get_value("Service Ticket", self.service_ticket, "category")
			source = frappe.db.get_value("Ticket Category", category, "checklist") if category else None
		if not source and self.amc_contract:
			source = frappe.db.get_value("AMC Contract", self.amc_contract, "checklist")
		if not source and self.installed_asset:
			source = frappe.db.get_value("Installed Asset", self.installed_asset, "checklist")
		for row in checklist_rows(source):
			self.append("checklist", row)

	def apply_coverage_and_charges(self):
		cov = coverage_for(self.installed_asset, self.scheduled_date)
		if self.amc_contract and cov["amc_contract"] != self.amc_contract:
			# a planned preventive visit always runs under its own contract
			contract_type, discount = frappe.db.get_value(
				"AMC Contract", self.amc_contract, ["contract_type", "parts_discount_percent"]
			)
			cov = {
				**decide_coverage(self.scheduled_date, None, contract_type),
				"parts_discount_percent": discount,
			}
		self.coverage = cov["coverage"]
		discount = flt(cov.get("parts_discount_percent"))
		warehouse = default_warehouse(self.technician)
		self.parts_amount = 0
		for row in self.spare_parts:
			row.warehouse = row.warehouse or warehouse
			row.is_chargeable = int(cov["parts_chargeable"])
			if row.is_chargeable:
				if not flt(row.rate):
					row.rate = discounted(selling_rate(row.item_code), discount)
				row.amount = flt(flt(row.qty) * flt(row.rate), row.precision("amount"))
				row.coverage_note = (
					_("Charged ({0}% AMC discount)").format(flt(discount)) if discount else _("Chargeable")
				)
			else:
				row.rate = row.amount = 0
				row.coverage_note = _(cov["note"])
			self.parts_amount += flt(row.amount)
		self.labour_amount = (
			flt(self.labour_hours) * setting_float("labour_rate") if cov["labour_chargeable"] else 0
		)
		if self.coverage != "Chargeable":
			self.callout_charge = 0
		elif self.is_new() and self.visit_type == "Breakdown" and not flt(self.callout_charge):
			self.callout_charge = setting_float("callout_charge")
		self.total_chargeable = flt(self.parts_amount) + flt(self.labour_amount) + flt(self.callout_charge)

	def after_insert(self):
		self.update_amc_plan("Scheduled")

	def on_update(self):
		if self.has_value_changed("status") and self.status == "Missed":
			self.update_amc_plan("Missed")

	# ------------------------------------------------------------ completion
	def before_submit(self):
		missing = [r.task for r in self.checklist if r.mandatory and not r.done]
		if missing:
			frappe.throw(
				_("Complete the mandatory checklist tasks: {0}").format(", ".join(missing)),
				title=_("Checklist"),
			)
		no_reading = [
			r.task for r in self.checklist if r.done and r.requires_reading and not (r.reading or "").strip()
		]
		if no_reading:
			frappe.throw(
				_("Record the readings for: {0}").format(", ".join(no_reading)), title=_("Checklist")
			)
		if not strip_html(self.work_done or "").strip():
			frappe.throw(_("Describe the work done before completing the visit."))
		validate_spare_parts(self)
		now = now_datetime()
		self.check_in_time = self.check_in_time or now
		self.check_out_time = now
		self.duration_hours = flt(
			(get_datetime(now) - get_datetime(self.check_in_time)).total_seconds() / 3600, 2
		)
		self.status = "Completed"

	def on_submit(self):
		stock_entry = issue_spare_parts(self)  # raises (and rolls everything back) if the stock is not there
		if stock_entry:
			self.db_set("stock_entry", stock_entry)
		self.update_amc_plan("Completed")
		self.update_ticket()
		if self.installed_asset:
			refresh_asset(self.installed_asset)
		update_technician_stats(self.technician)
		if flt(self.total_chargeable) > 0:
			# an invoicing problem (e.g. missing setup) must not undo a completed visit
			frappe.db.savepoint("service_visit_invoice")
			try:
				create_visit_invoice(self)
			except Exception as e:
				frappe.db.rollback(save_point="service_visit_invoice")
				frappe.log_error(title=f"ServiceDesk Pro: invoice for {self.name} failed")
				if hasattr(frappe, "clear_last_message"):
					frappe.clear_last_message()
				frappe.msgprint(
					_(
						"The visit is complete, but its invoice could not be created: {0}. Fix the setup and use <b>Create Invoice</b>."
					).format(frappe.utils.escape_html(str(e))),
					indicator="orange",
					title=_("Invoice Not Created"),
				)

	def update_ticket(self, cancelled: bool = False):
		if not self.service_ticket:
			return
		ticket = frappe.get_doc("Service Ticket", self.service_ticket)
		completed = frappe.db.count("Service Visit", {"service_ticket": ticket.name, "docstatus": 1})
		ticket.visit_count = completed
		if not cancelled and self.issue_resolved and ticket.status not in ("Resolved", "Closed", "Cancelled"):
			ticket.resolution_details = ticket.resolution_details or self.work_done
			ticket.first_time_fix = int(completed == 1)
			ticket.status = "Resolved"
		ticket.flags.ignore_permissions = True
		ticket.save()

	def update_amc_plan(self, status: str):
		if not self.amc_schedule_row:
			return
		keep_link = status in ("Scheduled", "Completed", "Missed")
		frappe.db.set_value(
			"AMC Visit Schedule",
			self.amc_schedule_row,
			{"status": status, "service_visit": self.name if keep_link else None},
			update_modified=False,
		)

	def before_cancel(self):
		if self.sales_invoice and frappe.db.get_value("Sales Invoice", self.sales_invoice, "docstatus") == 1:
			frappe.throw(_("Cancel Sales Invoice {0} first.").format(self.sales_invoice))

	def on_cancel(self):
		cancel_stock_entry(self.stock_entry)
		if self.sales_invoice and frappe.db.get_value("Sales Invoice", self.sales_invoice, "docstatus") == 0:
			frappe.delete_doc("Sales Invoice", self.sales_invoice, ignore_permissions=True)
		self.db_set("status", "Cancelled")
		planned = (
			frappe.db.get_value("AMC Visit Schedule", self.amc_schedule_row, "planned_date")
			if self.amc_schedule_row
			else None
		)
		self.update_amc_plan("Planned" if planned and getdate(planned) >= getdate(nowdate()) else "Missed")
		self.update_ticket(cancelled=True)
		if self.installed_asset:
			refresh_asset(self.installed_asset)

	def on_trash(self):
		self.update_amc_plan("Planned")

	# ------------------------------------------------------------ technician actions
	@frappe.whitelist()
	def check_in(self, latitude=None, longitude=None):
		self.check_permission("write")
		if self.docstatus != 0 or self.status not in ("Scheduled", "Missed"):
			frappe.throw(_("This visit is {0}.").format(_(self.status)))
		self.status = "In Progress"
		self.check_in_time = now_datetime()
		if latitude and longitude:
			self.check_in_latitude, self.check_in_longitude = flt(latitude, 6), flt(longitude, 6)
		self.save()
		if self.service_ticket:
			ticket = frappe.get_doc("Service Ticket", self.service_ticket)
			if ticket.status in ("Open", "Assigned", "Waiting on Customer"):
				ticket.status = "In Progress"
				ticket.flags.ignore_permissions = True
				ticket.save()

	@frappe.whitelist()
	def reschedule(self, scheduled_date, scheduled_time=None, technician: str | None = None):
		self.check_permission("write")
		if self.docstatus != 0 or self.status not in ("Scheduled", "Missed"):
			frappe.throw(_("Only scheduled or missed visits can be rescheduled."))
		if getdate(scheduled_date) < getdate(nowdate()):
			frappe.throw(_("The new date cannot be in the past."))
		self.scheduled_date, self.scheduled_time = scheduled_date, scheduled_time or self.scheduled_time
		if technician:
			self.technician = technician
		self.status = "Scheduled"
		self.save()
		self.update_amc_plan("Scheduled")

	@frappe.whitelist()
	def create_invoice(self):
		frappe.has_permission("Sales Invoice", "create", throw=True)
		if self.docstatus != 1:
			frappe.throw(_("Complete the visit first."))
		return create_visit_invoice(self)
