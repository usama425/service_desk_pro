// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Service SLA Compliance"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Priority", "Category", "Technician", "Customer", "Territory", "SLA Policy"], default: "Priority" },
		{ fieldname: "priority", label: __("Priority"), fieldtype: "Select", options: ["", "Low", "Medium", "High", "Critical"] },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Ticket Category" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "territory", label: __("Territory"), fieldtype: "Link", options: "Territory" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && ["response_met", "resolution_met"].includes(column.fieldname) && data[column.fieldname] !== null) {
			const v = data[column.fieldname];
			const color = v >= 95 ? "green" : v >= 80 ? "orange" : "red";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		if (data && column.fieldname === "breached" && data.breached) value = `<span style="color: var(--red-600)">${value}</span>`;
		return value;
	},
};
