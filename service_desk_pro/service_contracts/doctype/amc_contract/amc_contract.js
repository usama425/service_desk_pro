// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("AMC Contract", {
	setup(frm) {
		frm.set_query("installed_asset", "assets", () => ({ filters: { customer: frm.doc.customer, status: ["!=", "Decommissioned"] } }));
		frm.set_query("installed_asset", "visit_schedule", () => ({
			filters: { name: ["in", (frm.doc.assets || []).map((r) => r.installed_asset)] },
		}));
	},

	refresh(frm) {
		const d = frm.doc;
		if (d.docstatus === 0) {
			frm.add_custom_button(__("Regenerate Plans"), () =>
				frappe.confirm(__("Rebuild the visit and billing plans from the dates, assets and frequencies?"), () =>
					frm.call({ method: "regenerate_plans", doc: frm.doc }).then(() => frm.refresh_fields(["visit_schedule", "billing_schedule"]))
				)
			);
			frm.add_custom_button(__("Add All Customer Assets"), () => add_all_assets(frm));
		}
		if (d.docstatus === 1 && d.status !== "Cancelled") {
			const pending = (d.billing_schedule || []).filter((r) => !r.sales_invoice);
			if (pending.length) {
				frm.add_custom_button(__("Create Invoice"), () =>
					frappe.prompt(
						{
							fieldname: "row", fieldtype: "Select", label: __("Instalment"), reqd: 1,
							options: pending.map((r) => ({ value: r.name, label: `${frappe.datetime.str_to_user(r.due_date)} · ${format_currency(r.amount)}` })),
						},
						({ row }) =>
							frm.call("create_invoice", { row_name: row }).then(({ message }) => {
								frm.reload_doc();
								frappe.set_route("Form", "Sales Invoice", message);
							}),
						__("Invoice an Instalment"),
						__("Create")
					)
				, __("Billing"));
			}
			if (!d.renewed_by) {
				frm.add_custom_button(__("Renew"), () =>
					frm.call("make_renewal").then(({ message }) => frappe.new_doc("AMC Contract", message))
				).addClass(frappe.datetime.get_day_diff(d.end_date, frappe.datetime.get_today()) <= 30 ? "btn-primary" : "");
			}
			frm.call("get_summary").then(({ message: s }) => {
				if (!s) return;
				const items = [
					{ label: __("Days Left"), value: s.days_left >= 0 ? s.days_left : __("Ended"), color: s.days_left <= 30 ? "orange" : "" },
					{ label: __("Visits Done"), value: `${s.visits.Completed || 0} / ${(d.visit_schedule || []).length}` },
					{ label: __("Missed Visits"), value: s.visits.Missed || 0, color: s.visits.Missed ? "red" : "" },
					{ label: __("Next Visit"), value: s.next_visit ? frappe.datetime.str_to_user(s.next_visit) : "-" },
					{ label: __("Invoiced"), value: format_currency(s.billed || 0) },
					{ label: __("Outstanding"), value: format_currency(s.outstanding || 0), color: s.outstanding ? "orange" : "green" },
				];
				frm.dashboard.set_headline_alert(
					`<div class="sdp-summary">${items
						.map((i) => `<div class="sdp-summary__item ${i.color || ""}"><div class="label">${i.label}</div><div class="value">${frappe.utils.escape_html(String(i.value))}</div></div>`)
						.join("")}</div>`
				);
			});
		}
	},

	customer(frm) {
		frm.clear_table("assets");
		frm.refresh_field("assets");
	},
});

function add_all_assets(frm) {
	if (!frm.doc.customer) return frappe.msgprint(__("Select the customer first."));
	frappe.db
		.get_list("Installed Asset", { filters: { customer: frm.doc.customer, status: ["!=", "Decommissioned"] }, fields: ["name"], limit: 500 })
		.then((rows) => {
			const have = new Set((frm.doc.assets || []).map((r) => r.installed_asset));
			rows.filter((r) => !have.has(r.name)).forEach((r) => frm.add_child("assets", { installed_asset: r.name }));
			frm.refresh_field("assets");
			frappe.show_alert({ message: __("{0} assets in the contract", [(frm.doc.assets || []).length]), indicator: "green" });
		});
}
