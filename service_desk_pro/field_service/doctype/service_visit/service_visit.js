// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Service Visit", {
	setup(frm) {
		frm.set_query("technician", () => ({ filters: { status: "Active" } }));
		frm.set_query("installed_asset", () => ({ filters: frm.doc.customer ? { customer: frm.doc.customer } : {} }));
		frm.set_query("service_ticket", () => ({ filters: { status: ["not in", ["Closed", "Cancelled"]], ...(frm.doc.customer ? { customer: frm.doc.customer } : {}) } }));
		frm.set_query("item_code", "spare_parts", () => ({ filters: { disabled: 0, is_sales_item: 1 } }));
		frm.set_query("warehouse", "spare_parts", () => ({ filters: { is_group: 0 } }));
	},

	refresh(frm) {
		const d = frm.doc;
		if (!frm.is_new() && d.docstatus === 0) {
			if (["Scheduled", "Missed"].includes(d.status)) {
				frm.add_custom_button(__("Check In"), () => check_in(frm)).addClass("btn-primary");
				frm.add_custom_button(__("Reschedule"), () =>
					frappe.prompt(
						[
							{ fieldname: "scheduled_date", fieldtype: "Date", label: __("New Date"), reqd: 1, default: frappe.datetime.get_today() },
							{ fieldname: "scheduled_time", fieldtype: "Time", label: __("Time"), default: d.scheduled_time },
							{ fieldname: "technician", fieldtype: "Link", options: "Field Technician", label: __("Technician"), default: d.technician },
						],
						(v) => frm.call("reschedule", v).then(() => frm.reload_doc()),
						__("Reschedule Visit"),
						__("Reschedule")
					)
				);
			}
			frm.page.set_primary_action(__("Complete Visit"), () => frm.savesubmit());
		}
		if (d.docstatus === 1 && d.total_chargeable > 0 && !d.sales_invoice) {
			frm.add_custom_button(__("Create Invoice"), () =>
				frm.call("create_invoice").then(({ message }) => {
					frm.reload_doc();
					message && frappe.set_route("Form", "Sales Invoice", message);
				})
			).addClass("btn-primary");
		}
		if (d.stock_entry) frm.add_custom_button(__("Stock Entry"), () => frappe.set_route("Form", "Stock Entry", d.stock_entry), __("View"));
		if (d.sales_invoice) frm.add_custom_button(__("Sales Invoice"), () => frappe.set_route("Form", "Sales Invoice", d.sales_invoice), __("View"));
		if (d.service_ticket) frm.add_custom_button(__("Ticket"), () => frappe.set_route("Form", "Service Ticket", d.service_ticket), __("View"));
		if (!frm.is_new()) {
			const done = (d.checklist || []).filter((r) => r.done).length;
			if ((d.checklist || []).length) {
				frm.dashboard.add_progress(__("Checklist"), (done / d.checklist.length) * 100, __("{0} of {1} tasks done", [done, d.checklist.length]));
			}
			frm.dashboard.add_indicator(__("Coverage: {0}", [__(d.coverage || "Chargeable")]), service_desk.STATUS_COLORS[d.coverage] || "gray");
			if (d.total_chargeable) frm.dashboard.add_indicator(__("Chargeable: {0}", [format_currency(d.total_chargeable)]), "orange");
		}
	},

	service_ticket(frm) {
		if (!frm.doc.service_ticket) return;
		frappe.db.get_value("Service Ticket", frm.doc.service_ticket, ["customer", "installed_asset", "assigned_technician"]).then(({ message: t }) => {
			if (!t) return;
			frm.set_value({ customer: t.customer, installed_asset: t.installed_asset || frm.doc.installed_asset });
			if (!frm.doc.technician && t.assigned_technician) frm.set_value("technician", t.assigned_technician);
		});
	},
});

function check_in(frm) {
	const go = (pos) =>
		frm
			.call("check_in", pos ? { latitude: pos.coords.latitude, longitude: pos.coords.longitude } : {})
			.then(() => {
				frm.reload_doc();
				frappe.show_alert({ message: __("Checked in"), indicator: "green" });
			});
	if (!navigator.geolocation) return go(null);
	navigator.geolocation.getCurrentPosition(go, () => go(null), { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 });
}
