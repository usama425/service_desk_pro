// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Service Desk Settings", {
	setup(frm) {
		const by_company = (extra = {}) => () => ({ filters: { company: frm.doc.company, is_group: 0, ...extra } });
		frm.set_query("default_warehouse", by_company());
		frm.set_query("cost_center", by_company());
		frm.set_query("labour_item", () => ({ filters: { is_stock_item: 0, disabled: 0 } }));
		frm.set_query("amc_item", () => ({ filters: { is_stock_item: 0, disabled: 0 } }));
		frm.set_query("taxes_and_charges", () => ({ filters: { company: frm.doc.company } }));
		frm.set_query("selling_price_list", () => ({ filters: { selling: 1 } }));
	},
	refresh(frm) {
		frm.add_custom_button(__("Create Default Items"), () =>
			frm.call("setup_defaults").then(({ message }) => {
				frm.reload_doc();
				frappe.msgprint(message && message.length ? __("Created: {0}", [message.join(", ")]) : __("Everything was already set up."));
			})
		);
		frm.add_custom_button(__("Dispatch Board"), () => frappe.set_route("service-dispatch-board"));
	},
});
