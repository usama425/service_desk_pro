import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

ROLES = {
	# role: desk access
	"Service Manager": 1,
	"Service Dispatcher": 1,
	"Service Technician": 1,
	"Customer": 0,  # ERPNext's portal role; created only if missing
}

SKILLS = ["Electrical", "Mechanical", "HVAC", "Plumbing", "Electronics", "IT / Software"]

CHECKLISTS = {
	"General Preventive Maintenance": [
		# task, needs reading, unit, mandatory
		("Visual inspection for damage, leaks and corrosion", 0, "", 1),
		("Clean filters, vents and housing", 0, "", 1),
		("Check and tighten electrical connections", 0, "", 1),
		("Measure operating voltage", 1, "V", 1),
		("Measure operating temperature", 1, "°C", 0),
		("Test safety devices and alarms", 0, "", 1),
		("Update the service sticker on the unit", 0, "", 0),
	],
	"HVAC Preventive Maintenance": [
		("Clean or replace air filters", 0, "", 1),
		("Clean condenser and evaporator coils", 0, "", 1),
		("Check refrigerant pressure", 1, "psi", 1),
		("Measure supply air temperature", 1, "°C", 1),
		("Check drain line and pan", 0, "", 1),
		("Inspect fan belts and motors", 0, "", 0),
	],
}

CATEGORIES = [
	# name, required skill, default priority, expected hours, checklist
	("Not Working / Breakdown", "Electrical", "High", 2, None),
	("Electrical Fault", "Electrical", "High", 2, None),
	("No Cooling / Heating", "HVAC", "High", 3, "HVAC Preventive Maintenance"),
	("Noise or Vibration", "Mechanical", "Medium", 2, None),
	("Leakage", "Plumbing", "Medium", 2, None),
	("Display or Control Error", "Electronics", "Medium", 1.5, None),
	("Software / Connectivity", "IT / Software", "Low", 1, None),
	("Installation", None, "Medium", 4, None),
	("Inspection / Health Check", None, "Low", 1, "General Preventive Maintenance"),
]

ESCALATION = [
	# level, % of resolution time, notify role, technician, supervisor, reassign, raise priority
	(1, 75, None, 1, 0, 0, 0),
	(2, 100, "Service Dispatcher", 1, 1, 1, 0),
	(3, 150, "Service Manager", 0, 1, 0, 1),
]

SLA_POLICIES = {
	# name: (is_default, business hours, {priority: (response h, resolution h)})
	"Standard SLA": (1, 1, {"Critical": (2, 8), "High": (4, 16), "Medium": (8, 40), "Low": (16, 80)}),
	"Premium 24x7": (0, 0, {"Critical": (1, 4), "High": (2, 8), "Medium": (4, 24), "Low": (8, 48)}),
}


# Read access to the ERPNext / Frappe masters our roles pick from (Item for spare parts, Customer for tickets, ...)
READ_ACCESS = {
	"Customer": ("Service Manager", "Service Dispatcher", "Service Technician"),
	"Item": ("Service Manager", "Service Dispatcher", "Service Technician"),
	"Territory": ("Service Manager", "Service Dispatcher", "Service Technician"),
	"Contact": ("Service Manager", "Service Dispatcher", "Service Technician"),
	"Address": ("Service Manager", "Service Dispatcher", "Service Technician"),
	"Warehouse": ("Service Manager", "Service Technician"),
	"UOM": ("Service Manager", "Service Technician"),
	"Employee": ("Service Manager",),
	"Holiday List": ("Service Manager",),
	"Price List": ("Service Manager",),
	"Sales Taxes and Charges Template": ("Service Manager",),
	"Company": ("Service Manager",),
	"Cost Center": ("Service Manager",),
	# ERPNext checks Account permission for the logged-in user while building any invoice (party account),
	# so whoever completes a chargeable visit needs read on Account for the automatic invoice to be created.
	"Account": ("Service Manager", "Service Dispatcher", "Service Technician"),
}


def get_custom_fields() -> dict:
	"""Traceability links added to ERPNext documents created by ServiceDesk Pro."""
	ro = {"read_only": 1, "no_copy": 1}
	return {
		"Sales Invoice": [
			{
				"fieldname": "service_desk_section",
				"fieldtype": "Section Break",
				"label": "Field Service",
				"insert_after": "remarks",
				"collapsible": 1,
				"collapsible_depends_on": "eval:doc.service_visit || doc.amc_contract",
			},
			{
				"fieldname": "service_visit",
				"fieldtype": "Link",
				"label": "Service Visit",
				"options": "Service Visit",
				"insert_after": "service_desk_section",
				"search_index": 1,
				**ro,
			},
			{
				"fieldname": "service_desk_column",
				"fieldtype": "Column Break",
				"insert_after": "service_visit",
			},
			{
				"fieldname": "amc_contract",
				"fieldtype": "Link",
				"label": "AMC Contract",
				"options": "AMC Contract",
				"insert_after": "service_desk_column",
				"search_index": 1,
				**ro,
			},
		],
		"Stock Entry": [
			{
				"fieldname": "service_visit",
				"fieldtype": "Link",
				"label": "Service Visit",
				"options": "Service Visit",
				"insert_after": "remarks",
				"search_index": 1,
				**ro,
			},
		],
	}


def after_install():
	create_roles()
	create_masters()
	create_custom_fields(get_custom_fields(), update=True)
	grant_read_access()
	setup_settings()
	frappe.db.commit()
	print(_("ServiceDesk Pro installed. Open /desk/servicedesk-pro to get started."))


def after_migrate():
	create_custom_fields(get_custom_fields(), update=True)


def before_tests():
	frappe.clear_cache()
	after_install()


def before_uninstall():
	for doctype, fields in get_custom_fields().items():
		for field in fields:
			frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
		frappe.clear_cache(doctype=doctype)


def create_roles():
	for role, desk_access in ROLES.items():
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk_access}).insert(
				ignore_permissions=True
			)


def grant_read_access():
	"""Add read-only permission rules (Custom DocPerm) where a role has none yet. Never removes anything."""
	from frappe.permissions import add_permission

	for doctype, roles in READ_ACCESS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			customised = frappe.db.exists("Custom DocPerm", {"parent": doctype})
			source = "Custom DocPerm" if customised else "DocPerm"
			if frappe.db.exists(source, {"parent": doctype, "role": role, "permlevel": 0}):
				continue
			frappe.db.savepoint("service_desk_perm")
			try:
				add_permission(doctype, role, 0, "read")
			except Exception:
				frappe.db.rollback(save_point="service_desk_perm")
				frappe.log_error(title=f"ServiceDesk Pro: could not grant read on {doctype} to {role}")


def create_masters():
	for skill in SKILLS:
		if not frappe.db.exists("Service Skill", skill):
			frappe.get_doc({"doctype": "Service Skill", "skill_name": skill}).insert(ignore_permissions=True)

	for name, tasks in CHECKLISTS.items():
		if not frappe.db.exists("Service Checklist", name):
			frappe.get_doc(
				{
					"doctype": "Service Checklist",
					"checklist_name": name,
					"items": [
						{"task": t, "requires_reading": r, "unit": u, "mandatory": m} for t, r, u, m in tasks
					],
				}
			).insert(ignore_permissions=True)

	for name, skill, priority, hours, checklist in CATEGORIES:
		if not frappe.db.exists("Ticket Category", name):
			frappe.get_doc(
				{
					"doctype": "Ticket Category",
					"category_name": name,
					"required_skill": skill,
					"default_priority": priority,
					"expected_hours": hours,
					"checklist": checklist,
				}
			).insert(ignore_permissions=True)

	for name, (is_default, business_hours, targets) in SLA_POLICIES.items():
		if frappe.db.exists("Service SLA Policy", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Service SLA Policy",
				"policy_name": name,
				"is_default": is_default,
				"use_business_hours": business_hours,
				"priorities": [
					{"priority": p, "response_hours": resp, "resolution_hours": res}
					for p, (resp, res) in targets.items()
				],
				"escalation_levels": [
					{
						"level": level,
						"trigger_percent": pct,
						"notify_role": role,
						"notify_technician": tech,
						"notify_supervisor": sup,
						"reassign": reassign,
						"raise_priority": raise_priority,
					}
					for level, pct, role, tech, sup, reassign, raise_priority in ESCALATION
				],
			}
		).insert(ignore_permissions=True)


def _default_company() -> str | None:
	company = frappe.db.get_single_value("Global Defaults", "default_company")
	return company or frappe.db.get_value("Company", {}, "name", order_by="creation asc")


def setup_settings():
	"""Fill Service Desk Settings from the DocType defaults and whatever ERPNext already has set up."""
	settings = frappe.get_single("Service Desk Settings")
	for df in settings.meta.fields:
		if (
			df.default
			and df.fieldtype not in ("Section Break", "Column Break")
			and settings.get(df.fieldname) in (None, "")
		):
			settings.set(df.fieldname, df.default)
	settings.default_sla_policy = settings.default_sla_policy or "Standard SLA"
	if not settings.selling_price_list and frappe.db.exists("Price List", "Standard Selling"):
		settings.selling_price_list = "Standard Selling"
	company = settings.company or _default_company()
	if company:
		settings.company = company
		settings.cost_center = settings.cost_center or frappe.get_cached_value(
			"Company", company, "cost_center"
		)
		settings.default_warehouse = settings.default_warehouse or frappe.db.get_value(
			"Warehouse", {"company": company, "is_group": 0, "warehouse_name": "Stores"}, "name"
		)
	settings.flags.ignore_mandatory = True
	settings.flags.ignore_permissions = True
	settings.save()

	if company:
		# Items need ERPNext's item groups and UOMs, which only exist after the setup wizard. Never fail the install.
		frappe.db.savepoint("service_desk_defaults")
		try:
			from service_desk_pro.service_setup.doctype.service_desk_settings.service_desk_settings import (
				create_defaults,
			)

			create_defaults()
		except Exception:
			frappe.db.rollback(save_point="service_desk_defaults")
			if hasattr(frappe, "clear_last_message"):
				frappe.clear_last_message()
