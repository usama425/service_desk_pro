"""Pure business rules for ServiceDesk Pro: no database access, unit tested in tests/test_calculations.py.

A *schedule* describes business hours::

        {"start": 540, "end": 1080, "weekdays": {0, 1, 2, 3, 4}, "holidays": {date(2026, 12, 25)}}

``start`` / ``end`` are minutes after midnight, weekdays use Python's numbering (Monday = 0). ``None`` means 24x7.
"""

import math
from datetime import date, datetime, time, timedelta

from frappe.utils import add_months, cint, flt, get_datetime, getdate

PRIORITY_ORDER = ["Low", "Medium", "High", "Critical"]
OPEN_STATUSES = ("Open", "Assigned", "In Progress", "Waiting on Customer")
TICKET_FLOW = {
	"Open": {"Assigned", "In Progress", "Waiting on Customer", "Resolved", "Cancelled"},
	"Assigned": {"Open", "In Progress", "Waiting on Customer", "Resolved", "Cancelled"},
	"In Progress": {"Assigned", "Waiting on Customer", "Resolved", "Cancelled"},
	"Waiting on Customer": {"Assigned", "In Progress", "Resolved", "Cancelled"},
	"Resolved": {"Closed", "In Progress"},
	"Closed": set(),
	"Cancelled": set(),
}
VISIT_INTERVAL_MONTHS = {"Monthly": 1, "Bi-Monthly": 2, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}
BILLING_INTERVAL_MONTHS = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}
DAY_INDEX = {
	"Monday": 0,
	"Tuesday": 1,
	"Wednesday": 2,
	"Thursday": 3,
	"Friday": 4,
	"Saturday": 5,
	"Sunday": 6,
}


# ---------------------------------------------------------------- time helpers
def to_minutes(value) -> int:
	"""Minutes after midnight from "HH:MM[:SS]", datetime.time or timedelta (MariaDB TIME)."""
	if isinstance(value, timedelta):
		return int(value.total_seconds() // 60)
	if isinstance(value, time):
		return value.hour * 60 + value.minute
	parts = str(value).split(":")
	return int(parts[0]) * 60 + int(parts[1])


def make_schedule(start, end, working_days, holidays=()) -> dict | None:
	"""Build a schedule; returns None (24x7) when the hours or days are unusable."""
	weekdays = {DAY_INDEX[d.strip().title()] for d in working_days if d and d.strip().title() in DAY_INDEX}
	start_min, end_min = to_minutes(start), to_minutes(end)
	if not weekdays or end_min <= start_min:
		return None
	return {
		"start": start_min,
		"end": end_min,
		"weekdays": weekdays,
		"holidays": {getdate(h) for h in holidays},
	}


def _day_bounds(day: date, schedule: dict) -> tuple[datetime, datetime]:
	midnight = datetime.combine(day, time(0))
	return midnight + timedelta(minutes=schedule["start"]), midnight + timedelta(minutes=schedule["end"])


def is_working_day(day: date, schedule: dict) -> bool:
	return day.weekday() in schedule["weekdays"] and day not in schedule["holidays"]


def add_business_hours(start, hours: float, schedule: dict | None = None) -> datetime:
	"""``start`` plus ``hours`` of business time (calendar time when ``schedule`` is None)."""
	start = get_datetime(start)
	if not schedule:
		return start + timedelta(hours=flt(hours))
	remaining = flt(hours) * 60.0
	current = start
	for _guard in range(366 * 20):  # never loop forever on odd input
		if remaining <= 1e-9:
			return current
		day = current.date()
		day_start, day_end = _day_bounds(day, schedule)
		if not is_working_day(day, schedule) or current >= day_end:
			current = _day_bounds(day + timedelta(days=1), schedule)[0]
			continue
		current = max(current, day_start)
		available = (day_end - current).total_seconds() / 60.0
		if remaining <= available:
			return current + timedelta(minutes=remaining)
		remaining -= available
		current = _day_bounds(day + timedelta(days=1), schedule)[0]
	return current


def business_hours_between(start, end, schedule: dict | None = None) -> float:
	"""Business hours elapsed from ``start`` to ``end`` (calendar hours when ``schedule`` is None)."""
	start, end = get_datetime(start), get_datetime(end)
	if end <= start:
		return 0.0
	if not schedule:
		return (end - start).total_seconds() / 3600.0
	seconds, day = 0.0, start.date()
	while day <= end.date():
		if is_working_day(day, schedule):
			day_start, day_end = _day_bounds(day, schedule)
			span_start, span_end = max(day_start, start), min(day_end, end)
			if span_end > span_start:
				seconds += (span_end - span_start).total_seconds()
		day += timedelta(days=1)
	return seconds / 3600.0


# ---------------------------------------------------------------- SLA
def sla_state(
	now,
	opened_on,
	resolution_by,
	resolution_hours: float,
	paused_hours: float = 0,
	schedule: dict | None = None,
	at_risk_percent: float = 75,
	resolved_on=None,
	on_hold: bool = False,
) -> tuple[str, float]:
	"""(status, % of resolution time used). Status: On Track, At Risk, Breached, Paused or Met."""
	end = get_datetime(resolved_on or now)
	used = max(business_hours_between(opened_on, end, schedule) - flt(paused_hours), 0.0)
	percent = round(used / flt(resolution_hours) * 100, 1) if flt(resolution_hours) > 0 else 0.0
	if resolved_on:
		return (
			"Met"
			if not resolution_by or get_datetime(resolved_on) <= get_datetime(resolution_by)
			else "Breached"
		), percent
	if on_hold:
		return "Paused", percent
	if resolution_by and get_datetime(now) > get_datetime(resolution_by):
		return "Breached", percent
	if percent >= flt(at_risk_percent):
		return "At Risk", percent
	return "On Track", percent


def pending_escalations(levels: list[dict], percent_used: float, current_level: int) -> list[dict]:
	"""Escalation levels that are due and have not fired yet, lowest first."""
	due = [
		lvl
		for lvl in levels
		if cint(lvl["level"]) > cint(current_level) and flt(percent_used) >= flt(lvl["trigger_percent"])
	]
	return sorted(due, key=lambda lvl: cint(lvl["level"]))


def next_priority(priority: str) -> str:
	index = PRIORITY_ORDER.index(priority) if priority in PRIORITY_ORDER else 1
	return PRIORITY_ORDER[min(index + 1, len(PRIORITY_ORDER) - 1)]


def can_transition(old: str | None, new: str) -> bool:
	return old is None or old == new or new in TICKET_FLOW.get(old, set())


# ---------------------------------------------------------------- technician assignment
def is_eligible(tech: dict, required_skill: str | None, for_visit: bool = False) -> tuple[bool, str]:
	"""tech: {active, skills: {skill: proficiency}, covers, open_count, max_open, day_load, max_daily}."""
	if not tech.get("active"):
		return False, "not active"
	if required_skill and required_skill not in tech.get("skills", {}):
		return False, f"lacks {required_skill}"
	if not tech.get("covers", True):
		return False, "does not cover the territory"
	if (
		not for_visit
		and cint(tech.get("max_open"))
		and cint(tech.get("open_count")) >= cint(tech.get("max_open"))
	):
		return False, "at ticket limit"
	if (
		for_visit
		and cint(tech.get("max_daily"))
		and cint(tech.get("day_load")) >= cint(tech.get("max_daily"))
	):
		return False, "fully booked that day"
	return True, ""


def rank_technicians(
	technicians: list[dict], required_skill: str | None, strategy: str = "Best Match", for_visit: bool = False
) -> list[dict]:
	"""Eligible technicians, best first, each with a ``score`` and a human-readable ``reason``."""
	never = datetime(1900, 1, 1)
	ranked = []
	for tech in technicians:
		ok, _why = is_eligible(tech, required_skill, for_visit)
		if not ok:
			continue
		proficiency = cint(tech.get("skills", {}).get(required_skill, 0)) if required_skill else 3
		load = cint(tech.get("day_load")) if for_visit else cint(tech.get("open_count"))
		score = (
			proficiency * 10 + (15 if tech.get("is_primary") else 5) - load * 6 + flt(tech.get("rating")) * 2
		)
		bits = []
		if required_skill:
			bits.append(f"{required_skill} level {proficiency}")
		bits.append("home territory" if tech.get("is_primary") else "covers territory")
		bits.append(f"{load} {'visits that day' if for_visit else 'open tickets'}")
		if flt(tech.get("rating")):
			bits.append(f"rated {flt(tech.get('rating')):.1f}/5")
		ranked.append({**tech, "score": round(score, 2), "reason": ", ".join(bits)})

	last = lambda t: get_datetime(t.get("last_assigned_on")) if t.get("last_assigned_on") else never  # noqa: E731
	if strategy == "Round Robin":
		ranked.sort(key=lambda t: (last(t), t["name"]))
	elif strategy == "Least Busy":
		ranked.sort(
			key=lambda t: (
				cint(t.get("day_load")) if for_visit else cint(t.get("open_count")),
				last(t),
				t["name"],
			)
		)
	else:
		ranked.sort(key=lambda t: (-t["score"], last(t), t["name"]))
	return ranked


# ---------------------------------------------------------------- AMC contracts
def months_covered(start, end) -> int:
	"""Whole months from ``start`` to ``end`` inclusive (Jan 1 - Dec 31 is 12)."""
	start, after_end = getdate(start), getdate(end) + timedelta(days=1)
	months = (after_end.year - start.year) * 12 + (after_end.month - start.month)
	if after_end.day < start.day:
		months -= 1
	return max(months, 0)


def visit_dates(start, end, frequency: str) -> list[date]:
	"""One preventive visit in the middle of each service period of the contract."""
	interval = VISIT_INTERVAL_MONTHS.get(frequency)
	start, end = getdate(start), getdate(end)
	if not interval or end < start:
		return []
	count = max(months_covered(start, end) // interval, 1)
	period_days = ((end - start).days + 1) / count
	return [min(start + timedelta(days=round((k + 0.5) * period_days)), end) for k in range(count)]


def billing_plan(start, end, value: float, frequency: str) -> list[tuple[date, float]]:
	"""Instalments (due date, amount). Rounding differences go into the last instalment."""
	start, value = getdate(start), flt(value, 2)
	interval = BILLING_INTERVAL_MONTHS.get(frequency)
	if not interval or value <= 0:
		return [(start, value)] if value > 0 else []
	count = max(math.ceil(months_covered(start, end) / interval), 1)
	each = flt(value / count, 2)
	amounts = [each] * (count - 1) + [flt(value - each * (count - 1), 2)]
	return [(getdate(add_months(start, k * interval)), amounts[k]) for k in range(count)]


def decide_coverage(on_date, warranty_expiry=None, amc_contract_type: str | None = None) -> dict:
	"""What the customer pays for on a given date.

	AMC beats warranty; Comprehensive AMC covers parts and labour, Labour Only AMC covers labour only;
	warranty covers both; otherwise everything is chargeable.
	"""
	on_date = getdate(on_date)
	if amc_contract_type:
		return {
			"coverage": "AMC",
			"parts_chargeable": amc_contract_type == "Labour Only",
			"labour_chargeable": False,
			"note": f"AMC ({amc_contract_type})",
		}
	if warranty_expiry and on_date <= getdate(warranty_expiry):
		return {
			"coverage": "Warranty",
			"parts_chargeable": False,
			"labour_chargeable": False,
			"note": "Under warranty",
		}
	return {
		"coverage": "Chargeable",
		"parts_chargeable": True,
		"labour_chargeable": True,
		"note": "Chargeable",
	}


def discounted(rate: float, discount_percent: float) -> float:
	return flt(flt(rate) * (100 - flt(discount_percent)) / 100, 2)
