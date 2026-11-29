# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, nowdate

from service_desk_pro.tests.factories import (
	make_asset,
	make_contract,
	make_customer,
	make_item,
	make_technician,
	make_territory,
)


def _stock_setup():
	company = frappe.db.get_single_value("Service Desk Settings", "company") or frappe.db.get_value(
		"Company", {}, "name"
	)
	warehouse = (
		frappe.db.get_value("Warehouse", {"company": company, "is_group": 0}, "name") if company else None
	)
	return company, warehouse


@unittest.skipUnless(all(_stock_setup()) if frappe.db else False, "needs an ERPNext company with a warehouse")
class TestServiceVisit(FrappeTestCase):
	def setUp(self):
		from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry

		from service_desk_pro.service_setup.doctype.service_desk_settings.service_desk_settings import (
			create_defaults,
		)

		self.company, self.warehouse = _stock_setup()
		settings = frappe.get_single("Service Desk Settings")
		settings.company = self.company
		settings.default_warehouse = self.warehouse
		settings.labour_rate = 50
		settings.auto_submit_invoices = 0
		settings.save()
		create_defaults()
		self.territory = make_territory("_SDP Visit Region")
		self.customer = make_customer("_SDP Visit Customer", self.territory)
		self.asset = make_asset(self.customer, make_item("_SDP Pump"), "PMP-1", self.territory)
		self.part = make_item("_SDP Seal Kit", is_stock_item=1)
		make_stock_entry(
			item_code=self.part, target=self.warehouse, qty=10, basic_rate=20, company=self.company
		)
		self.technician = make_technician(
			"SDP Pump Tech", {"Mechanical": 3}, [self.territory], warehouse=self.warehouse
		)

	def tearDown(self):
		frappe.db.rollback()

	def visit(self, **kw):
		return frappe.get_doc(
			{
				"doctype": "Service Visit",
				"customer": self.customer,
				"installed_asset": self.asset,
				"technician": self.technician,
				"scheduled_date": nowdate(),
				"work_done": "Replaced the shaft seal.",
				"labour_hours": 2,
				"spare_parts": [{"item_code": self.part, "qty": 2, "rate": 35}],
				**kw,
			}
		).insert()

	def stock(self):
		return flt(
			frappe.db.get_value("Bin", {"item_code": self.part, "warehouse": self.warehouse}, "actual_qty")
		)

	def test_chargeable_visit_issues_stock_and_invoices(self):
		before = self.stock()
		v = self.visit()
		self.assertEqual((v.coverage, v.parts_amount, v.labour_amount), ("Chargeable", 70, 100))
		v.submit()
		self.assertTrue(v.stock_entry)
		self.assertEqual(self.stock(), before - 2)
		invoice = frappe.db.get_value("Service Visit", v.name, "sales_invoice")
		self.assertTrue(invoice)
		self.assertEqual(
			flt(frappe.db.get_value("Sales Invoice", invoice, "net_total")), 70 + 100 + flt(v.callout_charge)
		)

		frappe.delete_doc("Sales Invoice", invoice)  # draft
		v.reload()
		v.cancel()
		self.assertEqual(self.stock(), before)
		self.assertEqual(frappe.db.get_value("Stock Entry", v.stock_entry, "docstatus"), 2)

	def test_comprehensive_amc_covers_parts_and_labour(self):
		make_contract(self.customer, [self.asset], contract_type="Comprehensive").submit()
		v = self.visit()
		self.assertEqual((v.coverage, v.total_chargeable), ("AMC", 0))
		self.assertFalse(v.spare_parts[0].is_chargeable)
		v.submit()
		self.assertTrue(v.stock_entry)  # parts still leave the warehouse
		self.assertFalse(frappe.db.get_value("Service Visit", v.name, "sales_invoice"))

	def test_mandatory_checklist_blocks_completion(self):
		v = self.visit()
		v.append("checklist", {"task": "Pressure test", "mandatory": 1, "requires_reading": 1})
		v.save()
		self.assertRaises(frappe.ValidationError, v.submit)
