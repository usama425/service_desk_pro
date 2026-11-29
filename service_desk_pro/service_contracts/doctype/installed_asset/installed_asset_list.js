// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.listview_settings["Installed Asset"] = {
	add_fields: ["coverage", "status"],
	get_indicator(doc) {
		if (doc.status !== "Active") return service_desk.indicator(doc.status);
		return service_desk.indicator(doc.coverage, "coverage");
	},
};
