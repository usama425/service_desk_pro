import frappe
from frappe import _
from frappe.utils import cint, flt

from service_desk_pro.utils.calculations import make_schedule


def get_settings():
	return frappe.get_cached_doc("Service Desk Settings")


def setting(fieldname, default=None):
	value = get_settings().get(fieldname)
	return default if value in (None, "") else value


def setting_int(fieldname, default=0) -> int:
	return cint(setting(fieldname, default))


def setting_float(fieldname, default=0.0) -> float:
	return flt(setting(fieldname, default))


def require_setting(fieldname: str, label: str):
	value = get_settings().get(fieldname)
	if not value:
		frappe.throw(
			_("Set {0} in {1} first.").format(
				frappe.bold(_(label)),
				'<a href="/desk/service-desk-settings">' + _("Service Desk Settings") + "</a>",
			),
			title=_("Setup Required"),
		)
	return value


def get_company() -> str:
	company = (
		setting("company")
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
	)
	if not company:
		frappe.throw(_("Set the Company in Service Desk Settings first."), title=_("Setup Required"))
	return company


def get_business_schedule() -> dict | None:
	"""Business hours, working days and holidays (from the Holiday List) for business-hours SLAs.

	Cached for the current request: the SLA job evaluates many tickets in one go.
	"""
	cache = getattr(frappe.local, "service_desk_schedule", None)
	if cache is not None:
		return cache["value"]
	s = get_settings()
	holiday_list = s.holiday_list or (
		frappe.get_cached_value("Company", s.company, "default_holiday_list") if s.company else None
	)
	holidays = (
		frappe.get_all(
			"Holiday", filters={"parent": holiday_list, "parenttype": "Holiday List"}, pluck="holiday_date"
		)
		if holiday_list
		else []
	)
	value = make_schedule(
		s.business_hours_start or "09:00:00",
		s.business_hours_end or "18:00:00",
		(s.working_days or "").splitlines(),
		holidays,
	)
	frappe.local.service_desk_schedule = {"value": value}
	return value


def reset_schedule_cache():
	if hasattr(frappe.local, "service_desk_schedule"):
		del frappe.local.service_desk_schedule
