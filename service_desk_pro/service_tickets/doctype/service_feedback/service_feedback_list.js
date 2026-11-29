// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.listview_settings["Service Feedback"] = {
	add_fields: ["rating"],
	get_indicator(doc) {
		const stars = Math.round((doc.rating || 0) * 5);
		return [`${stars} ★`, stars >= 4 ? "green" : stars === 3 ? "orange" : "red", `rating,=,${doc.rating}`];
	},
};
