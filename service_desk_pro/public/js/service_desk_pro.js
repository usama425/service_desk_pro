// Shared desk helpers for ServiceDesk Pro.
frappe.provide("service_desk");

// Frappe 15 and later have doctype_subscribe on frappe.realtime; Frappe 14 has it on frappe.socketio
service_desk.realtime_doctype = (action, doctype) => {
	const client = frappe.realtime.doctype_subscribe ? frappe.realtime : frappe.socketio;
	if (client && client.socket && client[`doctype_${action}`]) client[`doctype_${action}`](doctype);
};

service_desk.STATUS_COLORS = {
	Open: "red",
	Assigned: "orange",
	"In Progress": "blue",
	"Waiting on Customer": "yellow",
	Resolved: "green",
	Closed: "gray",
	Cancelled: "gray",
	Scheduled: "blue",
	Completed: "green",
	Missed: "red",
	Draft: "gray",
	Active: "green",
	Expired: "gray",
	Renewed: "purple",
	"On Track": "green",
	"At Risk": "orange",
	Breached: "red",
	Paused: "yellow",
	Met: "green",
	AMC: "green",
	Warranty: "blue",
	Chargeable: "orange",
	"Not Covered": "gray",
	Low: "gray",
	Medium: "blue",
	High: "orange",
	Critical: "red",
};

service_desk.indicator = function (status, field = "status") {
	return [__(status), service_desk.STATUS_COLORS[status] || "gray", `${field},=,${status}`];
};

service_desk.pill = function (text) {
	const color = service_desk.STATUS_COLORS[text] || "gray";
	return `<span class="indicator-pill ${color}">${frappe.utils.escape_html(__(text || ""))}</span>`;
};

// "2h 15m left" / "overdue by 40m" relative to now
service_desk.countdown = function (target) {
	if (!target) return "";
	const diff = moment(target).diff(moment(), "minutes");
	const abs = Math.abs(diff);
	const text = abs >= 1440 ? `${Math.floor(abs / 1440)}d ${Math.floor((abs % 1440) / 60)}h` : `${Math.floor(abs / 60)}h ${abs % 60}m`;
	return diff >= 0 ? __("{0} left", [text]) : __("overdue by {0}", [text]);
};

// Instant pop-up when a ticket is assigned to me or escalates (published by service_desk_pro.utils.notify)
$(document).on("app_ready", function () {
	if (!frappe.realtime || service_desk._listening) return;
	service_desk._listening = true;
	frappe.realtime.on("service_desk_alert", (data) => {
		const link = data.doctype && data.name ? ` <a href="/desk/${frappe.router.slug(data.doctype)}/${encodeURIComponent(data.name)}">${__("Open")}</a>` : "";
		frappe.show_alert({ message: frappe.utils.escape_html(data.subject) + link, indicator: "orange" }, 10);
	});
});
