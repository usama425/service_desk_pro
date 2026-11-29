"""Test data builders. Needs ERPNext (Customer, Item, Territory); stock tests also need a company with a warehouse."""

import frappe
from frappe.utils import add_days, add_months, nowdate


def make_territory(name, parent=None):
	if frappe.db.exists("Territory", name):
		return name
	parent = (
		parent
		or frappe.db.get_value("Territory", {"is_group": 1, "parent_territory": ("in", ("", None))}, "name")
		or "All Territories"
	)
	if not frappe.db.exists("Territory", parent):
		frappe.get_doc({"doctype": "Territory", "territory_name": parent, "is_group": 1}).insert()
	return (
		frappe.get_doc(
			{"doctype": "Territory", "territory_name": name, "parent_territory": parent, "is_group": 1}
		)
		.insert()
		.name
	)


def make_customer(name="_SDP Customer", territory=None):
	if frappe.db.exists("Customer", name):
		return name
	group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or frappe.db.get_value(
		"Customer Group", {}, "name"
	)
	return (
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": group,
				"territory": territory or make_territory("_SDP Region"),
			}
		)
		.insert()
		.name
	)


def make_item(code, is_stock_item=0):
	if frappe.db.exists("Item", code):
		return code
	from erpnext.stock.doctype.item.test_item import make_item as erpnext_make_item

	return erpnext_make_item(code, {"is_stock_item": is_stock_item, "is_sales_item": 1}).name


def make_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert()
	return email


def make_technician(name, skills=None, territories=None, **kw):
	existing = frappe.db.get_value("Field Technician", {"technician_name": name})
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Field Technician",
				"technician_name": name,
				"user": make_user(f"{name.lower().replace(' ', '.')}@example.com"),
				"skills": [{"skill": s, "proficiency": p} for s, p in (skills or {}).items()],
				"territories": [
					{"territory": t, "is_primary": i == 0} for i, t in enumerate(territories or [])
				],
				**kw,
			}
		)
		.insert()
		.name
	)


def make_asset(customer, item_code, serial, territory=None, **kw):
	existing = frappe.db.get_value("Installed Asset", {"item_code": item_code, "serial_number": serial})
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Installed Asset",
				"customer": customer,
				"item_code": item_code,
				"serial_number": serial,
				"territory": territory,
				**kw,
			}
		)
		.insert()
		.name
	)


def make_contract(customer, assets, months=12, start=None, **kw):
	start = start or nowdate()
	return frappe.get_doc(
		{
			"doctype": "AMC Contract",
			"customer": customer,
			"start_date": start,
			"end_date": add_days(add_months(start, months), -1),
			"contract_value": 12000,
			"assets": [{"installed_asset": a} for a in assets],
			**kw,
		}
	).insert()
