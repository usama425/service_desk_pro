app_name = "service_desk_pro"
app_title = "ServiceDesk Pro"
app_publisher = "Usama Abdullah"
app_description = "Field service and AMC contract management on ERPNext: installed assets, service tickets with SLA timers and escalation, skill and territory based technician assignment, preventive visits from AMC contracts, spare parts issued from ERPNext stock and a customer portal"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe", "erpnext"]

add_to_apps_screen = [
	{
		"name": "service_desk_pro",
		"logo": "/assets/service_desk_pro/images/servicedesk-logo.svg",
		"title": "ServiceDesk Pro",
		"route": "/desk/servicedesk-pro",
		"has_permission": "service_desk_pro.utils.permissions.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/service_desk_pro/css/service_desk_pro.css"
app_include_js = "/assets/service_desk_pro/js/service_desk_pro.js"
web_include_css = "/assets/service_desk_pro/css/service_desk_portal.css"

# Extra buttons on ERPNext's Customer form
doctype_js = {"Customer": "public/js/customer.js"}

# Service links on ERPNext's Customer and Item dashboards
override_doctype_dashboards = {
	"Customer": "service_desk_pro.overrides.dashboards.customer_dashboard",
	"Item": "service_desk_pro.overrides.dashboards.item_dashboard",
}

# Installation
after_install = "service_desk_pro.install.after_install"
after_migrate = "service_desk_pro.install.after_migrate"
before_uninstall = "service_desk_pro.install.before_uninstall"
before_tests = "service_desk_pro.install.before_tests"

# Customer portal (ERPNext's "Customer" role, linked through Contact → Customer)
portal_menu_items = [
	{"title": "Service Requests", "route": "/service-requests", "role": "Customer"},
	{"title": "My Equipment", "route": "/my-equipment", "role": "Customer"},
]

# Technicians see their own work; customers see their own records
permission_query_conditions = {
	"Service Ticket": "service_desk_pro.utils.permissions.ticket_query",
	"Service Visit": "service_desk_pro.utils.permissions.visit_query",
	"Installed Asset": "service_desk_pro.utils.permissions.asset_query",
	"AMC Contract": "service_desk_pro.utils.permissions.amc_query",
	"Service Feedback": "service_desk_pro.utils.permissions.feedback_query",
}

has_permission = {
	"Service Ticket": "service_desk_pro.utils.permissions.has_ticket_permission",
	"Service Visit": "service_desk_pro.utils.permissions.has_visit_permission",
	"Installed Asset": "service_desk_pro.utils.permissions.has_customer_doc_permission",
	"AMC Contract": "service_desk_pro.utils.permissions.has_customer_doc_permission",
	"Service Feedback": "service_desk_pro.utils.permissions.has_feedback_permission",
}

# Keep visits and AMC billing plans in sync with ERPNext invoices
doc_events = {
	"Sales Invoice": {
		"on_submit": "service_desk_pro.utils.billing.on_sales_invoice_submit",
		"on_cancel": "service_desk_pro.utils.billing.on_sales_invoice_cancel",
		"on_trash": "service_desk_pro.utils.billing.on_sales_invoice_trash",
	},
	"User": {
		"on_trash": "service_desk_pro.utils.permissions.unlink_user_on_delete",
	},
}

scheduler_events = {
	"cron": {
		# SLA timers and escalation levels
		"*/10 * * * *": ["service_desk_pro.tasks.check_sla"],
	},
	"hourly": [
		"service_desk_pro.tasks.assign_waiting_tickets",
	],
	"daily": [
		"service_desk_pro.tasks.update_amc_status",
		"service_desk_pro.tasks.create_preventive_visits",
		"service_desk_pro.tasks.mark_missed_visits",
		"service_desk_pro.tasks.raise_amc_invoices",
		"service_desk_pro.tasks.send_renewal_reminders",
		"service_desk_pro.tasks.auto_close_resolved_tickets",
	],
}

jinja = {
	"methods": [
		"service_desk_pro.utils.jinja.get_service_settings",
		"service_desk_pro.utils.jinja.get_company_details",
	],
}
