// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Technician Performance"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "show_idle", label: __("Include Technicians Without Work"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && ["sla_met", "first_time_fix"].includes(column.fieldname) && data[column.fieldname] !== null) {
			const v = data[column.fieldname];
			value = `<span style="color: var(--${v >= 85 ? "green" : v >= 70 ? "orange" : "red"}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
