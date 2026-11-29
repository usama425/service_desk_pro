// ServiceDesk Pro additions to ERPNext's Customer form (doctype_js hook).
frappe.ui.form.on("Customer", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Service Ticket"), () => frappe.new_doc("Service Ticket", { customer: frm.doc.name }), __("Field Service"));
		frm.add_custom_button(__("Installed Asset"), () => frappe.new_doc("Installed Asset", { customer: frm.doc.name }), __("Field Service"));
		frm.add_custom_button(__("AMC Contract"), () => frappe.new_doc("AMC Contract", { customer: frm.doc.name }), __("Field Service"));
		frm.add_custom_button(__("Invite to Service Portal"), () =>
			frappe.confirm(
				__("Give this customer's primary contact a login to the service portal (/service-requests)?"),
				() =>
					frappe.xcall("service_desk_pro.api.invite_customer_user", { customer: frm.doc.name }).then((user) =>
						frappe.show_alert({ message: __("Portal access set up for {0}", [user]), indicator: "green" })
					)
			)
		, __("Field Service"));
	},
});
