// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Field Technician", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Open Tickets"), () =>
			frappe.set_route("List", "Service Ticket", { assigned_technician: frm.doc.name, status: ["not in", ["Resolved", "Closed", "Cancelled"]] })
		);
		frm.add_custom_button(__("Visits"), () => frappe.set_route("List", "Service Visit", { technician: frm.doc.name }));
		frm.dashboard.add_indicator(__("Open: {0}", [frm.doc.open_tickets || 0]), (frm.doc.open_tickets || 0) >= (frm.doc.max_open_tickets || 8) ? "red" : "blue");
		if (frm.doc.avg_rating) frm.dashboard.add_indicator(__("Rating: {0} / 5", [format_number(frm.doc.avg_rating, null, 1)]), frm.doc.avg_rating >= 4 ? "green" : "orange");
		if (frm.doc.first_time_fix_rate) frm.dashboard.add_indicator(__("First-Time Fix: {0}%", [format_number(frm.doc.first_time_fix_rate, null, 0)]), "green");
	},
});
