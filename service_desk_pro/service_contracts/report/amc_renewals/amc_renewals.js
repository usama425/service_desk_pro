// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["AMC Renewals"] = {
	filters: [
		{ fieldname: "within_days", label: __("Ending Within (Days)"), fieldtype: "Int", default: 60 },
		{ fieldname: "expired_days", label: __("Include Ended in Last (Days)"), fieldtype: "Int", default: 30 },
		{ fieldname: "not_renewed", label: __("Only Not Renewed"), fieldtype: "Check", default: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "days_left") {
			const color = data.days_left < 0 ? "red" : data.days_left <= 30 ? "orange" : "green";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
