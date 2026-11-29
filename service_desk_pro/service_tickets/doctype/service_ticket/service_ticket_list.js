// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.listview_settings["Service Ticket"] = {
	add_fields: ["status", "sla_status", "priority", "resolution_by"],
	get_indicator(doc) {
		if (["Open", "Assigned", "In Progress"].includes(doc.status) && ["Breached", "At Risk"].includes(doc.sla_status)) {
			return [__("SLA {0}", [__(doc.sla_status)]), doc.sla_status === "Breached" ? "red" : "orange", "sla_status,=," + doc.sla_status];
		}
		return service_desk.indicator(doc.status);
	},
	onload(listview) {
		listview.page.add_inner_button(__("Dispatch Board"), () => frappe.set_route("service-dispatch-board"));
	},
};
