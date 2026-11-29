// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Spare Parts Consumption"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "technician", label: __("Technician"), fieldtype: "Link", options: "Field Technician" },
		{ fieldname: "item_code", label: __("Spare Part"), fieldtype: "Link", options: "Item" },
	],
};
