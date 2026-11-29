// Dispatch Board: unassigned tickets by SLA deadline, technician lanes with workload and today's visits.
// Refreshes itself whenever a Service Ticket or Service Visit changes (realtime list_update events).
frappe.pages["service-dispatch-board"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Dispatch Board"), single_column: true });
	wrapper.dispatch_board = new service_desk.DispatchBoard(page);
};

frappe.pages["service-dispatch-board"].on_page_show = function (wrapper) {
	wrapper.dispatch_board && wrapper.dispatch_board.show();
};

frappe.pages["service-dispatch-board"].on_page_hide = function (wrapper) {
	wrapper.dispatch_board && wrapper.dispatch_board.hide();
};

frappe.provide("service_desk");

service_desk.DispatchBoard = class DispatchBoard {
	constructor(page) {
		this.page = page;
		this.territory = page.add_field({
			fieldname: "territory", label: __("Territory"), fieldtype: "Link", options: "Territory", change: () => this.refresh(),
		});
		page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh");
		page.add_inner_button(__("New Ticket"), () => frappe.new_doc("Service Ticket"));
		page.add_inner_button(__("All Open Tickets"), () =>
			frappe.set_route("List", "Service Ticket", { status: ["not in", ["Resolved", "Closed", "Cancelled"]] })
		);
		this.$body = $(`<div>
			<div class="sdp-board-counts"></div>
			<div class="sdp-board">
				<div class="sdp-lane sdp-unassigned"></div>
				<div class="sdp-lanes"></div>
			</div></div>`).appendTo(page.main);
		this.$body.on("click", ".sdp-card-ticket", (e) => {
			if ($(e.target).closest("button").length) return;
			frappe.set_route("Form", "Service Ticket", $(e.currentTarget).attr("data-name"));
		});
		this.$body.on("click", ".sdp-assign", (e) => {
			e.stopPropagation();
			this.assign_dialog($(e.currentTarget).attr("data-name"));
		});
		this._on_update = (data) => {
			if (data && ["Service Ticket", "Service Visit"].includes(data.doctype)) this.schedule_refresh();
		};
	}

	show() {
		this.refresh();
		service_desk.realtime_doctype("subscribe", "Service Ticket");
		service_desk.realtime_doctype("subscribe", "Service Visit");
		frappe.realtime.on("list_update", this._on_update);
		// countdowns tick every minute without hitting the server
		this.ticker = setInterval(() => this.update_countdowns(), 60 * 1000);
	}

	hide() {
		frappe.realtime.off("list_update", this._on_update);
		clearInterval(this.ticker);
	}

	schedule_refresh() {
		clearTimeout(this._pending);
		this._pending = setTimeout(() => this.refresh(), 800);
	}

	refresh() {
		return frappe
			.xcall("service_desk_pro.api.get_dispatch_board", { territory: this.territory.get_value() || null })
			.then((data) => this.render(data));
	}

	render(data) {
		const c = data.counts;
		this.$body.find(".sdp-board-counts").html(
			[
				[__("Open"), c.open, "blue"],
				[__("Unassigned"), c.unassigned, c.unassigned ? "red" : "green"],
				[__("At Risk"), c.at_risk, c.at_risk ? "orange" : "green"],
				[__("Breached"), c.breached, c.breached ? "red" : "green"],
				[__("Visits Today"), c.visits_today, "blue"],
			]
				.map(([label, value, color]) => `<span class="indicator-pill ${color}">${label}: ${value}</span>`)
				.join("")
		);
		this.$body.find(".sdp-unassigned").html(
			`<h5>${__("Unassigned")} <span class="text-muted">${data.unassigned.length}</span></h5>` +
				(data.unassigned.map((t) => this.ticket_card(t, true)).join("") || `<div class="sdp-empty">${__("Every ticket has a technician.")}</div>`)
		);
		this.$body.find(".sdp-lanes").html(data.technicians.map((t) => this.lane(t)).join("") || `<div class="sdp-empty">${__("No technicians yet.")}</div>`);
	}

	ticket_card(t, unassigned) {
		const esc = frappe.utils.escape_html;
		const sla = (t.sla_status || "On Track").toLowerCase().replace(/\s+/g, "-");
		return `<div class="sdp-card-ticket p-${(t.priority || "").toLowerCase()}" data-name="${esc(t.name)}">
			<span class="t">${esc(t.subject)}</span>
			<div class="m">${esc(t.customer_name || "")}${t.item_name ? " · " + esc(t.item_name) : ""}</div>
			<div class="m">${service_desk.pill(t.priority)} ${t.category ? esc(t.category) : ""} ${t.territory ? "· " + esc(t.territory) : ""}</div>
			<div class="d-flex justify-content-between align-items-center mt-1">
				<span class="sla ${sla}" data-due="${esc(t.resolution_by || "")}">${esc(__(t.sla_status || "On Track"))} · ${esc(service_desk.countdown(t.resolution_by))}</span>
				${unassigned ? `<button class="btn btn-xs btn-primary sdp-assign" data-name="${esc(t.name)}">${__("Assign")}</button>` : `<span class="m">${esc(__(t.status))}</span>`}
			</div></div>`;
	}

	lane(t) {
		const esc = frappe.utils.escape_html;
		const pct = t.max_open ? Math.min(Math.round((t.open_count / t.max_open) * 100), 100) : 0;
		const load = pct >= 100 ? "full" : pct >= 75 ? "busy" : "";
		const visits = t.visits.length
			? t.visits
					.map((v) => `<div class="sdp-visit">🛠 ${esc((v.scheduled_time || "").slice(0, 5))} ${esc(v.customer_name || "")} · ${esc(__(v.visit_type))} · ${esc(__(v.status))}</div>`)
					.join("")
			: `<div class="sdp-empty">${__("No visits today")}</div>`;
		return `<div class="sdp-lane">
			<h5><a href="/desk/field-technician/${encodeURIComponent(t.name)}">${esc(t.technician_name)}</a>
				${t.status !== "Active" ? service_desk.pill(t.status) : `<span class="text-muted">${t.open_count}/${t.max_open}</span>`}</h5>
			<div class="sdp-load ${load}"><span style="width:${pct}%"></span></div>
			${t.tickets.map((k) => this.ticket_card(k, false)).join("") || `<div class="sdp-empty">${__("No open tickets")}</div>`}
			${visits}
		</div>`;
	}

	update_countdowns() {
		this.$body.find(".sla[data-due]").each((_, el) => {
			const due = $(el).attr("data-due");
			if (!due) return;
			const label = $(el).text().split("·")[0].trim();
			$(el).text(`${label} · ${service_desk.countdown(due)}`);
		});
	}

	assign_dialog(ticket) {
		frappe.xcall("service_desk_pro.utils.assignment.get_ticket_suggestions", { ticket }).then((s) => {
			const esc = frappe.utils.escape_html;
			const d = new frappe.ui.Dialog({ title: __("Assign {0}", [ticket]) });
			d.$body.html(
				(s.ranked.length
					? s.ranked
							.map(
								(t, i) => `<div class="sdp-suggestion"><div><b>${i + 1}. ${esc(t.technician_name)}</b><div class="why">${esc(t.reason)}</div></div>
								<button class="btn btn-sm ${i === 0 ? "btn-primary" : "btn-default"}" data-tech="${esc(t.name)}">${__("Assign")}</button></div>`
							)
							.join("")
					: `<p class="text-muted">${__("No eligible technician.")}</p>`) +
					s.excluded.map((t) => `<div class="sdp-suggestion"><span class="text-muted">${esc(t.technician_name)}</span><span class="why">${esc(t.reason)}</span></div>`).join("")
			);
			d.$body.on("click", "[data-tech]", (e) => {
				frappe.xcall("service_desk_pro.api.assign_ticket", { ticket, technician: $(e.currentTarget).attr("data-tech") }).then(() => {
					d.hide();
					this.refresh();
				});
			});
			d.show();
		});
	}
};
