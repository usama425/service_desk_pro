// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Service Ticket", {
	setup(frm) {
		frm.set_query("installed_asset", () => ({ filters: frm.doc.customer ? { customer: frm.doc.customer } : {} }));
		frm.set_query("assigned_technician", () => ({ filters: { status: "Active" } }));
		frm.set_query("contact", () => ({
			query: "frappe.contacts.doctype.contact.contact.contact_query",
			filters: { link_doctype: "Customer", link_name: frm.doc.customer },
		}));
		frm.set_query("address", () => ({
			query: "frappe.contacts.doctype.address.address.address_query",
			filters: { link_doctype: "Customer", link_name: frm.doc.customer },
		}));
	},

	refresh(frm) {
		frm.set_df_property("status", "read_only", frm.is_new() ? 0 : 1);
		if (frm.is_new()) return;
		show_sla(frm);
		add_actions(frm);
	},

	installed_asset(frm) {
		if (!frm.doc.installed_asset) return;
		frappe.db.get_value("Installed Asset", frm.doc.installed_asset, ["customer", "service_skill"]).then(({ message }) => {
			if (message && message.customer && !frm.doc.customer) frm.set_value("customer", message.customer);
		});
	},

	category(frm) {
		if (!frm.doc.category || frm.doc.priority) return;
		frappe.db.get_value("Ticket Category", frm.doc.category, "default_priority").then(({ message }) => {
			if (message && message.default_priority) frm.set_value("priority", message.default_priority);
		});
	},
});

function show_sla(frm) {
	const d = frm.doc;
	if (!d.resolution_by) return;
	const open = !["Resolved", "Closed", "Cancelled"].includes(d.status);
	const items = [
		{ label: __("SLA"), value: __(d.sla_status || "On Track"), color: { Breached: "red", "At Risk": "orange", Met: "green", "On Track": "green" }[d.sla_status] },
		{ label: __("Time Used"), value: `${format_number(d.sla_used_percent || 0, null, 0)}%` },
		{
			label: __("Respond By"),
			value: d.first_responded_on ? (d.response_sla_met ? __("Met") : __("Late")) : service_desk.countdown(d.response_by),
			color: d.first_responded_on ? (d.response_sla_met ? "green" : "red") : "",
		},
		{ label: __("Resolve By"), value: open ? service_desk.countdown(d.resolution_by) : (d.resolution_sla_met ? __("Met") : __("Late")) },
		{ label: __("Escalation"), value: d.escalation_level ? __("Level {0}", [d.escalation_level]) : "-", color: d.escalation_level ? "red" : "" },
		{ label: __("Coverage"), value: __(d.coverage || "Chargeable") },
	];
	frm.dashboard.set_headline_alert(
		`<div class="sdp-summary">${items
			.map((i) => `<div class="sdp-summary__item ${i.color || ""}"><div class="label">${i.label}</div><div class="value">${frappe.utils.escape_html(String(i.value))}</div></div>`)
			.join("")}</div>`
	);
}

function add_actions(frm) {
	const d = frm.doc;
	const staff = frappe.user.has_role(["Service Manager", "Service Dispatcher", "System Manager"]);
	const open = !["Resolved", "Closed", "Cancelled"].includes(d.status);

	if (open && staff) {
		frm.add_custom_button(__("Choose Technician"), () => suggestion_dialog(frm), __("Assign"));
		frm.add_custom_button(__("Best Match"), () =>
			frm.call("auto_assign").then(({ message }) => {
				frm.reload_doc();
				frappe.show_alert({ message: __("Assigned to {0}", [message.technician_name]), indicator: "green" });
			})
		, __("Assign"));
	}
	if (open) {
		frm.add_custom_button(__("Schedule Visit"), () => schedule_dialog(frm), __("Actions"));
		frm.add_custom_button(__("Reply to Customer"), () => reply_dialog(frm), __("Actions"));
	}
	const set_status = (status, extra = {}) => frm.call("change_status", { status, ...extra }).then(() => frm.reload_doc());
	if (d.status === "Assigned") frm.add_custom_button(__("Start Work"), () => set_status("In Progress")).addClass("btn-primary");
	if (["Assigned", "In Progress"].includes(d.status)) frm.add_custom_button(__("Waiting on Customer"), () => set_status("Waiting on Customer"), __("Status"));
	if (d.status === "Waiting on Customer") frm.add_custom_button(__("Resume Work"), () => set_status("In Progress")).addClass("btn-primary");
	if (open) {
		frm.add_custom_button(__("Resolve"), () =>
			frappe.prompt(
				[
					{ fieldname: "resolution", fieldtype: "Small Text", label: __("Resolution"), reqd: 1 },
					{ fieldname: "root_cause", fieldtype: "Select", label: __("Root Cause"),
					  options: ["", "Hardware Failure", "Wear and Tear", "User Error", "Power / Environment", "Software", "Installation", "Other"] },
				],
				(v) => set_status("Resolved", v),
				__("Resolve Ticket"),
				__("Resolve")
			)
		, __("Status"));
		frm.add_custom_button(__("Cancel Ticket"), () =>
			frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }, (v) => set_status("Cancelled", v), __("Cancel Ticket"), __("Cancel Ticket"))
		, __("Status"));
	}
	if (d.status === "Resolved") {
		frm.add_custom_button(__("Close"), () => set_status("Closed")).addClass("btn-primary");
		frm.add_custom_button(__("Reopen"), () => set_status("In Progress"), __("Status"));
	}
}

function suggestion_dialog(frm) {
	frm.call("get_suggestions").then(({ message: s }) => {
		const esc = frappe.utils.escape_html;
		const d = new frappe.ui.Dialog({ title: __("Assign Technician"), size: "large" });
		const head = `<p class="text-muted">${s.required_skill ? __("Needs skill: {0}", [esc(s.required_skill)]) : __("No specific skill needed")}
			${s.territory ? " · " + __("Territory: {0}", [esc(s.territory)]) : ""}</p>`;
		const ranked = s.ranked.length
			? s.ranked
					.map(
						(t, i) => `<div class="sdp-suggestion"><div><b>${i + 1}. ${esc(t.technician_name)}</b>${i === 0 ? ` ${service_desk.pill("Best Match")}` : ""}
							<div class="why">${esc(t.reason)}</div></div>
							<button class="btn btn-sm ${i === 0 ? "btn-primary" : "btn-default"}" data-tech="${esc(t.name)}">${__("Assign")}</button></div>`
					)
					.join("")
			: `<div class="text-muted">${__("Nobody matches. See below why technicians were left out.")}</div>`;
		const excluded = s.excluded.length
			? `<details class="mt-3"><summary class="text-muted">${__("Not eligible ({0})", [s.excluded.length])}</summary>
				${s.excluded.map((t) => `<div class="sdp-suggestion"><span>${esc(t.technician_name)}</span><span class="why">${esc(t.reason)}</span></div>`).join("")}</details>`
			: "";
		d.$body.html(head + ranked + excluded);
		d.$body.on("click", "[data-tech]", (e) => {
			frm.call("assign", { technician: $(e.currentTarget).attr("data-tech") }).then(() => {
				d.hide();
				frm.reload_doc();
			});
		});
		d.show();
	});
}

function schedule_dialog(frm) {
	frappe.prompt(
		[
			{ fieldname: "scheduled_date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.get_today() },
			{ fieldname: "scheduled_time", fieldtype: "Time", label: __("Time") },
			{ fieldname: "technician", fieldtype: "Link", options: "Field Technician", label: __("Technician"), default: frm.doc.assigned_technician,
			  get_query: () => ({ filters: { status: "Active" } }) },
		],
		(v) =>
			frm.call("schedule_visit", v).then(({ message }) => {
				frm.reload_doc();
				frappe.show_alert({ message: __("Visit {0} scheduled", [message]), indicator: "green" });
			}),
		__("Schedule Visit"),
		__("Schedule")
	);
}

function reply_dialog(frm) {
	frappe.prompt(
		[
			{ fieldname: "message", fieldtype: "Text Editor", label: __("Message"), reqd: 1 },
			{ fieldname: "wait_for_customer", fieldtype: "Check", label: __("Waiting for the customer's answer (pauses the SLA)") },
		],
		(v) =>
			frm.call("reply_to_customer", v).then(({ message: emailed }) => {
				frm.reload_doc();
				frappe.show_alert({ message: emailed ? __("Reply emailed and shown in the portal") : __("Reply shown in the customer portal"), indicator: "green" });
			}),
		__("Reply to Customer"),
		__("Send")
	);
}
