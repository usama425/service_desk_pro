// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Installed Asset", {
	setup(frm) {
		frm.set_query("address", () => ({
			query: "frappe.contacts.doctype.address.address.address_query",
			filters: { link_doctype: "Customer", link_name: frm.doc.customer },
		}));
		frm.set_query("site_contact", () => ({
			query: "frappe.contacts.doctype.contact.contact.contact_query",
			filters: { link_doctype: "Customer", link_name: frm.doc.customer },
		}));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Service Ticket"), () =>
			frappe.new_doc("Service Ticket", { customer: frm.doc.customer, installed_asset: frm.doc.name })
		, __("Create"));
		frm.add_custom_button(__("AMC Contract"), () =>
			frappe.model.with_doctype("AMC Contract", () => {
				const doc = frappe.model.get_new_doc("AMC Contract");
				doc.customer = frm.doc.customer;
				frappe.model.add_child(doc, "assets").installed_asset = frm.doc.name;
				frappe.set_route("Form", "AMC Contract", doc.name);
			})
		, __("Create"));
		frm.call("get_summary").then(({ message: s }) => {
			if (!s) return;
			const items = [
				{ label: __("Coverage"), value: __(s.coverage), color: { AMC: "green", Warranty: "green", "Not Covered": "orange" }[s.coverage] },
				{ label: __("Warranty"), value: s.warranty_days_left === null ? "-" : s.warranty_days_left >= 0 ? __("{0} days left", [s.warranty_days_left]) : __("Expired") },
				{ label: __("Open Tickets"), value: s.open_tickets, color: s.open_tickets ? "orange" : "" },
				{ label: __("Visits"), value: s.visits },
				{ label: __("Next Preventive"), value: s.next_preventive_date ? frappe.datetime.str_to_user(s.next_preventive_date) : "-" },
			];
			frm.dashboard.set_headline_alert(
				`<div class="sdp-summary">${items
					.map((i) => `<div class="sdp-summary__item ${i.color || ""}"><div class="label">${i.label}</div><div class="value">${frappe.utils.escape_html(String(i.value))}</div></div>`)
					.join("")}</div>`
			);
		});
	},
});
