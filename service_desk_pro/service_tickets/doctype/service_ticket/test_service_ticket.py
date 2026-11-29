# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

from datetime import timedelta

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from service_desk_pro.tests.factories import (
	make_asset,
	make_customer,
	make_item,
	make_technician,
	make_territory,
)


class TestServiceTicket(FrappeTestCase):
	def setUp(self):
		frappe.db.set_single_value("Service Desk Settings", "auto_assign", 1)
		frappe.db.set_single_value("Service Desk Settings", "assignment_strategy", "Best Match")
		self.region = make_territory("_SDP North")
		self.city = make_territory("_SDP Lahore", self.region)
		self.customer = make_customer("_SDP Ticket Customer", self.city)
		self.item = make_item("_SDP Chiller")
		self.asset = make_asset(self.customer, self.item, "CH-001", self.city)
		self.electrician = make_technician("SDP Electra", {"Electrical": 5}, [self.region])
		self.hvac = make_technician("SDP Coolio", {"HVAC": 3}, [self.region])

	def tearDown(self):
		frappe.db.rollback()

	def ticket(self, **kw):
		return frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"subject": "Chiller not cooling",
				"customer": self.customer,
				"installed_asset": self.asset,
				"category": "No Cooling / Heating",
				"sla_policy": "Premium 24x7",
				**kw,
			}
		).insert()

	def test_24x7_deadlines_from_priority(self):
		t = self.ticket(priority="High")
		opened = get_datetime(t.opened_on)
		self.assertEqual(get_datetime(t.response_by), opened + timedelta(hours=2))
		self.assertEqual(get_datetime(t.resolution_by), opened + timedelta(hours=8))
		self.assertEqual(t.sla_status, "On Track")

	def test_category_priority_and_auto_assignment(self):
		t = self.ticket()
		self.assertEqual(t.priority, "High")  # the category's default
		self.assertEqual(t.assigned_technician, self.hvac)  # HVAC skill, covers North > Lahore
		self.assertEqual(t.status, "Assigned")
		user = frappe.db.get_value("Field Technician", self.hvac, "user")
		self.assertTrue(
			frappe.db.exists("ToDo", {"reference_name": t.name, "allocated_to": user, "status": "Open"})
		)

	def test_waiting_on_customer_pauses_the_clock(self):
		t = self.ticket(priority="High")
		original_deadline = get_datetime(t.resolution_by)
		t.status = "Waiting on Customer"
		t.save()
		frappe.db.set_value("Service Ticket", t.name, "on_hold_since", add_to_date(now_datetime(), hours=-2))
		t.reload()
		t.status = "In Progress"
		t.save()
		self.assertAlmostEqual(t.paused_hours, 2, delta=0.05)
		self.assertAlmostEqual(
			(get_datetime(t.resolution_by) - original_deadline).total_seconds() / 3600, 2, delta=0.05
		)
		self.assertTrue(t.first_responded_on)

	def test_resolution_rules_and_transitions(self):
		t = self.ticket()
		t.status = "Resolved"
		self.assertRaises(frappe.ValidationError, t.save)  # needs a resolution
		t.reload()
		t.resolution_details = "Replaced the fan capacitor."
		t.status = "Resolved"
		t.save()
		self.assertTrue(t.resolved_on)
		self.assertEqual(t.sla_status, "Met")
		t.status = "Closed"
		t.save()
		t.status = "In Progress"
		self.assertRaises(frappe.ValidationError, t.save)  # closed is final

	def test_escalation_reassigns_and_logs(self):
		from service_desk_pro.tasks import _check_ticket

		backup = frappe.get_doc("Field Technician", self.electrician)
		backup.append(
			"skills", {"skill": "HVAC", "proficiency": 1}
		)  # can take over, but is not the first choice
		backup.save()
		t = self.ticket(
			priority="High", opened_on=add_to_date(now_datetime(), hours=-12)
		)  # 8h target -> 150% used
		first = t.assigned_technician
		_check_ticket(t.name, now_datetime())
		t.reload()
		self.assertEqual(t.sla_status, "Breached")
		self.assertEqual(t.escalation_level, 3)
		self.assertEqual([e.level for e in t.escalations], [1, 2, 3])
		self.assertNotEqual(t.assigned_technician, first)  # level 2 hands it to the next best technician
