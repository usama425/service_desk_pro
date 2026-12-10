"""Pure-logic tests: no database needed."""

from datetime import date, datetime, time, timedelta

try:
	from frappe.tests import UnitTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as UnitTestCase

from service_desk_pro.utils.calculations import (
	add_business_hours,
	billing_plan,
	business_hours_between,
	can_transition,
	decide_coverage,
	discounted,
	is_eligible,
	is_working_day,
	make_schedule,
	months_covered,
	next_priority,
	pending_escalations,
	rank_technicians,
	sla_state,
	to_minutes,
	visit_dates,
)

# Mon-Fri 09:00-18:00, Christmas off. 2026-12-25 is a Friday.
SCHEDULE = make_schedule(
	"09:00:00", "18:00:00", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], [date(2026, 12, 25)]
)


class TestBusinessHours(UnitTestCase):
	def test_rolls_over_the_weekend(self):
		# Friday 17:00 + 2h -> Monday 10:00
		self.assertEqual(add_business_hours("2026-11-06 17:00:00", 2, SCHEDULE), datetime(2026, 11, 9, 10, 0))

	def test_starts_at_opening_time(self):
		self.assertEqual(add_business_hours("2026-11-09 07:30:00", 1, SCHEDULE), datetime(2026, 11, 9, 10, 0))
		self.assertEqual(
			add_business_hours("2026-11-09 19:00:00", 1, SCHEDULE), datetime(2026, 11, 10, 10, 0)
		)

	def test_skips_holidays(self):
		# Thursday 24 Dec 17:00 + 2h: 1h on Thursday, Friday is Christmas, weekend -> Monday 28 Dec 10:00
		self.assertEqual(
			add_business_hours("2026-12-24 17:00:00", 2, SCHEDULE), datetime(2026, 12, 28, 10, 0)
		)

	def test_24x7(self):
		self.assertEqual(add_business_hours("2026-11-06 17:00:00", 10, None), datetime(2026, 11, 7, 3, 0))

	def test_hours_between(self):
		self.assertEqual(business_hours_between("2026-11-06 17:00:00", "2026-11-09 10:00:00", SCHEDULE), 2.0)
		self.assertEqual(business_hours_between("2026-11-07 10:00:00", "2026-11-08 18:00:00", SCHEDULE), 0.0)
		self.assertEqual(business_hours_between("2026-11-06 17:00:00", "2026-11-07 03:00:00", None), 10.0)

	def test_bad_schedule_means_24x7(self):
		self.assertIsNone(make_schedule("18:00", "09:00", ["Monday"]))
		self.assertIsNone(make_schedule("09:00", "18:00", []))


class TestSLA(UnitTestCase):
	opened = "2026-11-09 09:00:00"  # Monday
	deadline = "2026-11-10 09:00:00"  # 9 business hours later (Tuesday 09:00)

	def state(self, now, **kw):
		return sla_state(now, self.opened, self.deadline, 9, schedule=SCHEDULE, at_risk_percent=75, **kw)

	def test_statuses(self):
		self.assertEqual(self.state("2026-11-09 12:00:00"), ("On Track", 33.3))
		self.assertEqual(self.state("2026-11-09 16:00:00"), ("At Risk", 77.8))
		self.assertEqual(self.state("2026-11-10 11:00:00")[0], "Breached")
		self.assertEqual(self.state("2026-11-09 16:00:00", on_hold=True)[0], "Paused")

	def test_paused_time_is_not_counted(self):
		self.assertEqual(self.state("2026-11-09 16:00:00", paused_hours=3)[1], 44.4)

	def test_resolved(self):
		self.assertEqual(self.state("2026-11-12 09:00:00", resolved_on="2026-11-09 15:00:00")[0], "Met")
		self.assertEqual(self.state("2026-11-12 09:00:00", resolved_on="2026-11-10 10:00:00")[0], "Breached")

	def test_escalation_levels(self):
		levels = [
			{"level": 1, "trigger_percent": 75},
			{"level": 2, "trigger_percent": 100},
			{"level": 3, "trigger_percent": 150},
		]
		self.assertEqual([lvl["level"] for lvl in pending_escalations(levels, 80, 0)], [1])
		# a job that missed a run fires every level that has become due, in order
		self.assertEqual([lvl["level"] for lvl in pending_escalations(levels, 160, 0)], [1, 2, 3])
		self.assertEqual([lvl["level"] for lvl in pending_escalations(levels, 160, 2)], [3])
		self.assertEqual(pending_escalations(levels, 50, 0), [])

	def test_priority_and_transitions(self):
		self.assertEqual(next_priority("Low"), "Medium")
		self.assertEqual(next_priority("Critical"), "Critical")
		self.assertTrue(can_transition("Open", "Assigned"))
		self.assertTrue(can_transition("Resolved", "In Progress"))
		self.assertFalse(can_transition("Closed", "In Progress"))
		self.assertFalse(can_transition("Cancelled", "Open"))


def tech(
	name,
	skills=None,
	covers=True,
	primary=False,
	open_count=0,
	max_open=8,
	rating=0,
	last=None,
	day_load=0,
	max_daily=6,
):
	return {
		"name": name,
		"active": True,
		"skills": skills or {},
		"covers": covers,
		"is_primary": primary,
		"open_count": open_count,
		"max_open": max_open,
		"rating": rating,
		"last_assigned_on": last,
		"day_load": day_load,
		"max_daily": max_daily,
	}


class TestAssignment(UnitTestCase):
	def test_filters_by_skill_territory_and_capacity(self):
		techs = [
			tech("no-skill", {"Electrical": 5}),
			tech("elsewhere", {"HVAC": 5}, covers=False),
			tech("full", {"HVAC": 5}, open_count=8, max_open=8),
			tech("ok", {"HVAC": 2}),
		]
		self.assertEqual([t["name"] for t in rank_technicians(techs, "HVAC")], ["ok"])

	def test_best_match_weighs_skill_territory_and_load(self):
		expert_busy = tech("expert", {"HVAC": 5}, open_count=3)  # 50 + 5 - 18 = 37
		local_junior = tech("local", {"HVAC": 2}, primary=True)  # 20 + 15 - 0 = 35
		expert_free = tech("free", {"HVAC": 5}, open_count=1)  # 50 + 5 - 6 = 49
		ranked = rank_technicians([expert_busy, local_junior, expert_free], "HVAC")
		self.assertEqual([t["name"] for t in ranked], ["free", "expert", "local"])
		self.assertIn("HVAC level 5", ranked[0]["reason"])

	def test_round_robin_and_least_busy(self):
		techs = [
			tech("a", last="2026-11-02 10:00:00", open_count=1),
			tech("b", last="2026-11-01 10:00:00", open_count=4),
			tech("c", last=None, open_count=2),
		]
		self.assertEqual([t["name"] for t in rank_technicians(techs, None, "Round Robin")], ["c", "b", "a"])
		self.assertEqual([t["name"] for t in rank_technicians(techs, None, "Least Busy")], ["a", "c", "b"])

	def test_visits_use_daily_capacity(self):
		techs = [
			tech("booked", day_load=6, max_daily=6, open_count=0),
			tech("free", day_load=2, open_count=50, max_open=8),
		]
		# ticket limits do not apply to visits, daily visit limits do
		self.assertEqual([t["name"] for t in rank_technicians(techs, None, for_visit=True)], ["free"])


class TestContracts(UnitTestCase):
	def test_months_covered(self):
		self.assertEqual(months_covered("2026-01-01", "2026-12-31"), 12)
		self.assertEqual(months_covered("2026-01-15", "2027-01-14"), 12)
		self.assertEqual(months_covered("2026-01-15", "2026-02-13"), 0)

	def test_visit_dates_mid_period(self):
		dates = visit_dates("2026-01-01", "2026-12-31", "Quarterly")
		self.assertEqual([str(d) for d in dates], ["2026-02-16", "2026-05-18", "2026-08-17", "2026-11-16"])
		self.assertEqual(len(visit_dates("2026-01-01", "2026-12-31", "Monthly")), 12)
		self.assertEqual(len(visit_dates("2026-01-01", "2026-03-31", "Yearly")), 1)
		self.assertEqual(visit_dates("2026-01-01", "2026-12-31", "None"), [])

	def test_billing_plan(self):
		plan = billing_plan("2026-01-01", "2026-12-31", 10000, "Quarterly")
		self.assertEqual(
			[(str(d), a) for d, a in plan],
			[("2026-01-01", 2500), ("2026-04-01", 2500), ("2026-07-01", 2500), ("2026-10-01", 2500)],
		)
		monthly = billing_plan("2026-01-01", "2026-12-31", 1000, "Monthly")
		self.assertEqual(len(monthly), 12)
		self.assertAlmostEqual(sum(a for _d, a in monthly), 1000, places=2)
		self.assertEqual(monthly[-1][1], 83.37)
		self.assertEqual(
			billing_plan("2026-01-01", "2026-12-31", 5000, "Upfront"), [(date(2026, 1, 1), 5000)]
		)

	def test_coverage_rules(self):
		amc = decide_coverage("2026-06-01", "2027-01-01", "Comprehensive")
		self.assertEqual(
			(amc["coverage"], amc["parts_chargeable"], amc["labour_chargeable"]), ("AMC", False, False)
		)
		labour_only = decide_coverage("2026-06-01", None, "Labour Only")
		self.assertEqual((labour_only["parts_chargeable"], labour_only["labour_chargeable"]), (True, False))
		warranty = decide_coverage("2026-06-01", "2026-06-01")
		self.assertEqual(warranty["coverage"], "Warranty")
		expired = decide_coverage("2026-06-02", "2026-06-01")
		self.assertEqual((expired["coverage"], expired["parts_chargeable"]), ("Chargeable", True))
		self.assertEqual(discounted(200, 15), 170)


class TestDaysAndEligibility(UnitTestCase):
	def test_to_minutes(self):
		self.assertEqual(to_minutes("09:30"), 570)
		self.assertEqual(to_minutes("09:30:59"), 570)
		self.assertEqual(to_minutes(time(8, 15)), 495)
		self.assertEqual(to_minutes(timedelta(hours=1)), 60)

	def test_working_days(self):
		schedule = {"weekdays": {0, 1, 2, 3, 4}, "holidays": {date(2026, 12, 25)}}
		self.assertTrue(is_working_day(date(2026, 12, 24), schedule))
		self.assertFalse(is_working_day(date(2026, 12, 25), schedule))
		self.assertFalse(is_working_day(date(2026, 12, 26), schedule))  # Saturday

	def test_eligibility(self):
		tech = {
			"active": 1,
			"skills": {"HVAC": "Expert"},
			"covers": True,
			"open_count": 4,
			"max_open": 5,
			"day_load": 3,
			"max_daily": 3,
		}
		self.assertEqual(is_eligible(tech, "HVAC"), (True, ""))
		self.assertEqual(is_eligible({**tech, "active": 0}, None)[1], "not active")
		self.assertEqual(is_eligible(tech, "Plumbing")[1], "lacks Plumbing")
		self.assertEqual(is_eligible({**tech, "covers": False}, None)[1], "does not cover the territory")
		self.assertEqual(is_eligible({**tech, "open_count": 5}, None)[1], "at ticket limit")
		self.assertEqual(is_eligible(tech, None, for_visit=True)[1], "fully booked that day")
