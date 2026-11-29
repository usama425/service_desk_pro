# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from service_desk_pro.tests.factories import (
	make_asset,
	make_contract,
	make_customer,
	make_item,
	make_technician,
	make_territory,
)


class TestAMCContract(FrappeTestCase):
	def setUp(self):
		self.territory = make_territory("_SDP AMC Region")
		self.customer = make_customer("_SDP AMC Customer", self.territory)
		item = make_item("_SDP Generator")
		self.assets = [make_asset(self.customer, item, f"GEN-{i}", self.territory) for i in (1, 2)]
		self.technician = make_technician("SDP Gen Tech", {"Electrical": 4}, [self.territory])

	def tearDown(self):
		frappe.db.rollback()

	def test_plans_are_generated(self):
		c = make_contract(
			self.customer, self.assets, visit_frequency="Quarterly", billing_frequency="Quarterly"
		)
		self.assertEqual(len(c.visit_schedule), 8)  # 4 visits x 2 assets
		self.assertEqual(len(c.billing_schedule), 4)
		self.assertAlmostEqual(sum(flt(r.amount) for r in c.billing_schedule), 12000, places=2)

	def test_overlapping_contract_is_refused(self):
		make_contract(self.customer, self.assets[:1]).submit()
		self.assertRaises(
			frappe.ValidationError,
			make_contract,
			self.customer,
			self.assets[:1],
			start=add_days(nowdate(), 30),
		)

	def test_coverage_flows_to_tickets(self):
		c = make_contract(self.customer, self.assets, sla_policy="Premium 24x7")
		c.submit()
		self.assertEqual(frappe.db.get_value("Installed Asset", self.assets[0], "coverage"), "AMC")
		t = frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"subject": "Will not start",
				"customer": self.customer,
				"installed_asset": self.assets[0],
				"priority": "Medium",
			}
		).insert()
		self.assertEqual((t.coverage, t.amc_contract, t.sla_policy), ("AMC", c.name, "Premium 24x7"))
		self.assertFalse(t.is_chargeable)

	def test_preventive_visits_are_created_ahead(self):
		# the job commits per row, so drive its two steps directly to keep the test transaction clean
		from service_desk_pro.tasks import _create_visit, due_plan_rows

		c = make_contract(self.customer, self.assets[:1], visit_frequency="Quarterly")
		c.visit_schedule[0].planned_date = add_days(nowdate(), 2)
		c.save()
		c.submit()
		for due in due_plan_rows():
			_create_visit(due)
		row = frappe.db.get_value(
			"AMC Visit Schedule", c.visit_schedule[0].name, ["status", "service_visit"], as_dict=True
		)
		self.assertEqual(row.status, "Scheduled")
		visit = frappe.get_doc("Service Visit", row.service_visit)
		self.assertEqual(
			(visit.visit_type, visit.technician, visit.coverage), ("Preventive", self.technician, "AMC")
		)
