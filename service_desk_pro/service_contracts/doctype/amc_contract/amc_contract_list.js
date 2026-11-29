// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.listview_settings["AMC Contract"] = {
	add_fields: ["status", "end_date", "docstatus"],
	has_indicator_for_draft: true,
	get_indicator(doc) {
		if (doc.status === "Active" && frappe.datetime.get_day_diff(doc.end_date, frappe.datetime.get_today()) <= 30) {
			return [__("Renewal Due"), "orange", "status,=,Active"];
		}
		return service_desk.indicator(doc.status);
	},
};
