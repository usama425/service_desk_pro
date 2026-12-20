<div align="center">

<img src="service_desk_pro/public/images/servicedesk-logo.svg" width="72" alt="ServiceDesk Pro logo">

# ServiceDesk Pro

**Field service and AMC contract management on ERPNext**

Installed Base · Service Tickets with SLA Timers & Escalation · Skill-Based Dispatch · Preventive Visits from AMC · Spares from ERPNext Stock · Customer Portal

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-v14%20%7C%20v15%20%7C%20v16-2F9E44)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

ServiceDesk Pro runs an after-sales service business:
- every machine you have installed at a customer site, with its warranty and maintenance contract
- every breakdown call, with response and resolution timers that escalate on their own when they slip
- every engineer visit: the right technician (by skill, area and workload), the checklist, the spare parts used and the customer's signature

It is built on **ERPNext**:
- customers, items, territories and holiday lists are ERPNext's own
- spare parts leave the technician's van stock through real **Stock Entries**
- chargeable work and AMC instalments become **Sales Invoices**

## Table of contents

- [Features](#features)
- [How a breakdown flows](#how-a-breakdown-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [SLA timers and escalation](#sla-timers-and-escalation)
- [How technicians are chosen](#how-technicians-are-chosen)
- [Who pays: coverage rules](#who-pays-coverage-rules)
- [Roles and permissions](#roles-and-permissions)
- [Customer portal](#customer-portal)
- [Reports and dashboard](#reports-and-dashboard)
- [Automation](#automation)
- [ERPNext integration](#erpnext-integration)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)
- [Roadmap](#roadmap)
- [License](#license)

## Features

### Installed base
- **Installed Assets**:
  - the ERPNext item (model), serial number and site address/contact
  - territory, installation date and warranty expiry
  - the skill needed to service it, and its preventive checklist
- **Live coverage**: the asset shows AMC / Warranty / Not Covered, its active contract, last service and next preventive visit. It updates as contracts start, expire or are cancelled.

### AMC contracts
- **Comprehensive** (parts + labour) or **Labour Only** (parts charged, with an optional discount).
- **Preventive visit plan** is generated automatically: one visit per asset in the middle of each service period (monthly to yearly).
- **Billing plan**: upfront or instalments, with rounding differences going into the last instalment.
- **Overlap guard**: an asset can't be covered by two contracts for the same period.
- **Instalment invoices** are raised automatically before their due date, or on demand.
- **Renewal**:
  - one click drafts the next term
  - reminders at 30 days, 7 days and on the last day
  - an **AMC Renewals** report

### Service tickets
- **Raised in the portal or the desk**, with the customer, asset, category and priority. The category supplies the default priority and the skill needed.
- **SLA timers**:
  - Respond By and Resolve By, from the SLA policy and the priority
  - counted in **business hours** (working days, opening hours, ERPNext Holiday List) or 24x7
- **Pause on "Waiting on Customer"**: the clock stops, and the deadline moves out by exactly the time spent waiting.
- **Escalation levels** fire automatically:
  - e.g. at 75% notify the technician; at 100% notify dispatchers and the supervisor and reassign; at 150% notify managers and raise the priority
  - every escalation is logged on the ticket
- **Auto-assignment**: on creation, the best technician by skill, territory and workload, with the reason recorded. A ToDo, a desk notification and a realtime pop-up go to the technician.
- **Strict status flow**: Open → Assigned → In Progress → Waiting on Customer → Resolved → Closed. A resolution is required, reopening is allowed, and Closed and Cancelled are final.
- **Reply to Customer**: messages appear in the portal (and are emailed when possible). Internal comments stay internal.

### Field visits
- **Breakdown visits** are scheduled from the ticket. **Preventive visits** are created from AMC plans a week ahead, with a technician assigned for that day's capacity.
- **Check In** records the time (and GPS location from the browser) and moves the ticket to In Progress.
- **Checklist**: mandatory tasks and required readings (with units) must be filled in before the visit can be completed.
- **Spare parts**:
  - issued from the technician's **van warehouse** with an ERPNext **Material Issue Stock Entry** when the visit is completed
  - ERPNext itself refuses if the stock isn't there
  - cancelling the visit cancels the Stock Entry
- **Charges follow coverage**: covered parts and labour cost nothing. Chargeable parts (price list rate, less any AMC discount), labour hours and a call-out charge go on a **Sales Invoice**.
- **Customer signature** on the job sheet. The **Visit Report** PDF is available in the portal.
- **"Problem fixed" resolves the ticket**, and first-time fixes are tracked.

### Dispatch board
- **Unassigned tickets** sorted by resolution deadline, with live countdowns and priority colours.
- **Technician lanes** show open tickets against capacity (load bar) and today's visits.
- **Assign** shows the ranked suggestions with the reasons, and why others were left out.
- **Realtime**: the board refreshes itself when any ticket or visit changes.

## How a breakdown flows

```mermaid
sequenceDiagram
    participant C as Customer (portal)
    participant SD as ServiceDesk Pro
    participant T as Technician
    participant E as ERPNext

    C->>SD: Raise request (asset, problem, urgency)
    SD-->>SD: Coverage (AMC / warranty / chargeable), SLA deadlines
    SD-->>T: Auto-assign by skill + territory + workload (ToDo, realtime alert)
    T->>SD: Schedule visit, check in on site
    loop every 10 minutes
        SD-->>SD: SLA status; fire escalation levels (notify, reassign, raise priority)
    end
    T->>SD: Checklist, readings, parts used, customer signature, "problem fixed"
    SD->>E: Stock Entry (Material Issue) from van warehouse
    SD->>E: Sales Invoice for chargeable parts + labour
    SD-->>C: Ticket resolved, visit report PDF, rate the service
    C->>SD: Feedback (stars) closes the ticket
```

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **Service Setup** | Service Desk Settings *(single)*, Service Skill, Ticket Category, Field Technician, Technician Skill *(child)*, Technician Territory *(child)*, Service SLA Policy, SLA Priority Target *(child)*, SLA Escalation Level *(child)*, Service Checklist, Service Checklist Item *(child)* |
| **Service Contracts** | Installed Asset, AMC Contract *(submittable)*, AMC Contract Asset *(child)*, AMC Visit Schedule *(child)*, AMC Billing Schedule *(child)* |
| **Service Tickets** | Service Ticket, Service Ticket Escalation *(child)*, Service Feedback |
| **Field Service** | Service Visit *(submittable)*, Service Visit Checklist *(child)*, Service Visit Spare Part *(child)* |

That is 22 DocTypes, plus:
- 3 portal pages and a desk Dispatch Board
- 6 script reports
- 8 number cards and 4 charts
- 3 print formats and a workspace

The names never clash with ERPNext's own (Issue, Service Level Agreement, Maintenance Visit, Asset, Warranty Claim) or with HRMS. They were checked against the v14, v15 and v16 DocType and report lists.

## Installation

Use the branch that matches your bench:

| Branch | Frappe and ERPNext | Python |
|---|---|---|
| [`version-16`](https://github.com/usama425/service_desk_pro/tree/version-16) | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/service_desk_pro/tree/version-15) | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/service_desk_pro/tree/version-14) | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-16      # if not installed yet
bench get-app https://github.com/usama425/service_desk_pro --branch version-16

bench --site your-site.local install-app erpnext service_desk_pro
bench --site your-site.local migrate
```

Requirements: Frappe and ERPNext, v14, v15 or v16 (the same version for both).

On install, ServiceDesk Pro adds:
- **Roles**: Service Manager, Service Dispatcher and Service Technician. Customers use ERPNext's **Customer** role in the portal.
- **Read access** for those roles to the ERPNext masters they pick from: Item, Customer, Territory, Warehouse and Contact, plus Account (ERPNext checks it for the logged-in user while building the invoice of a completed visit). These are added as Custom DocPerms, and nothing is removed.
- **Starter data**:
  - skills: Electrical, Mechanical, HVAC, Plumbing, Electronics, IT
  - nine ticket categories with skills and priorities
  - two checklists: General and HVAC preventive maintenance
  - two SLA policies with three escalation levels: **Standard** (business hours) and **Premium 24x7**
- **Custom fields** linking Sales Invoices and Stock Entries back to their visit or contract.
- **Settings**: the company, cost center and Stores warehouse are filled in if ERPNext is already set up, and the service items (labour, AMC) are created. If ERPNext's setup wizard hasn't run yet, the install still succeeds. Use **Service Desk Settings → Create Default Items** afterwards.

## Getting started

1. In **Service Desk Settings**:
   1. check the company, the spares warehouse and the selling price list
   2. set the business hours and holiday list
   3. click **Create Default Items** if the labour and AMC items are empty
2. Add **Field Technicians**:
   - user, skills with proficiency, territories (covering a parent territory covers its children)
   - van warehouse, ticket and daily visit limits
3. Register the customer's equipment as **Installed Assets**.
4. Sell an **AMC Contract**. Check the generated visit and billing plans, then submit.
5. Customers raise requests at `/service-requests`. Invite their contact from the **Customer** form with **Field Service → Invite to Service Portal**. Staff can also log tickets in the desk.
6. Watch the **Dispatch Board** (`/desk/service-dispatch-board`) and the **ServiceDesk Pro** workspace.

## SLA timers and escalation

| | Standard SLA (business hours) | Premium 24x7 |
|---|---|---|
| Critical | respond 2h · resolve 8h | respond 1h · resolve 4h |
| High | 4h · 16h | 2h · 8h |
| Medium | 8h · 40h | 4h · 24h |
| Low | 16h · 80h | 8h · 48h |

- **Business hours**: deadlines skip nights, non-working days and every date in the Holiday List. For example, Friday 17:00 + 2h is Monday 10:00.
- **Pause**: while a ticket is *Waiting on Customer*, the clock stops. When work resumes, the paused business hours are added to the resolution deadline.
- **Status**:
  - *On Track* until the at-risk threshold (75% by default)
  - then *At Risk*, then *Breached* after the deadline
  - *Met* or *Breached* once resolved
- **Escalation**: a job every 10 minutes fires each level whose threshold has been reached. If the job missed a run, it fires the skipped levels in order. A level can notify a role, a user, the technician and their supervisor, reassign the ticket and raise its priority. Each firing is logged in the ticket's Escalations table.

## How technicians are chosen

1. **Eligible**:
   - active
   - has the skill the category (or asset) needs
   - covers the ticket's territory, including parent territories in ERPNext's Territory tree
   - under their open-ticket limit (or daily visit limit for preventive visits)
2. **Ranked** by the strategy in settings:
   - **Best Match** (default): proficiency × 10, + 15 for the home territory or + 5 if covered, − 6 per open ticket, + 2 × rating
   - **Least Busy**
   - **Round Robin**: whoever was assigned longest ago goes first
3. The reason is stored on the ticket (e.g. *"HVAC level 3, home territory, 1 open tickets, rated 4.6/5"*). The dispatcher's Assign dialog shows the same ranking, and the reason each excluded technician was left out.

## Who pays: coverage rules

| Coverage | Parts | Labour | Call-out |
|---|---|---|---|
| **AMC – Comprehensive** | covered | covered | — |
| **AMC – Labour Only** | charged (price list rate − contract discount) | covered | — |
| **Warranty** (until warranty expiry) | covered | covered | — |
| **Chargeable** | charged | charged (hours × labour rate) | charged |

AMC takes precedence over warranty. Coverage is decided on the visit date, and the job sheet shows why each part was or wasn't charged.

## Roles and permissions

| Role | Access |
|---|---|
| **Service Manager** | Everything: settings, SLA policies, contracts, reports |
| **Service Dispatcher** | Tickets, visits and assets. Assigns technicians from the Dispatch Board. Reads contracts |
| **Service Technician** | Desk user. Sees and works on **only the tickets and visits assigned to them**: check in, checklist, parts, complete |
| **Customer** | ERPNext portal user. Only their own company's equipment, submitted contracts, tickets, completed visit reports and feedback |
| **Sales Manager / Sales User** | Sell and read AMC contracts and installed assets |

Restrictions are enforced with `permission_query_conditions` and `has_permission` hooks, so they also apply to `/api/resource`.

A portal login belongs to a customer through a **Contact linked to that Customer** or, on v15 and later, the Customer's **Portal Users** table.

## Customer portal

| Page | What customers can do |
|---|---|
| `/service-requests` | See open and past requests with target resolution times, and raise a new one (equipment, problem type, urgency) |
| `/service-request?ticket=…` | Progress steps, engineer, coverage, SLA target, engineer visits with **Visit Report PDF**, messages with the service desk, and a **star rating** once resolved |
| `/my-equipment` | Every unit with coverage badge, warranty, AMC end date, last and next service. Contract PDFs, upcoming visits, and "Report a problem" |

## Reports and dashboard

| Report | Shows |
|---|---|
| **Service SLA Compliance** | Per priority / category / technician / customer / territory / policy: response and resolution on-time %, average response and resolution hours, breached, escalated |
| **Service Ticket Analysis** | Per category / equipment model / customer / root cause: repeat failures (within 30 days), MTTR, MTBF, first-time fix %, chargeable %, rating |
| **Technician Performance** | Assigned, resolved, on-time %, average resolution, first-time fix %, visits, hours on site, rating, amount billed |
| **AMC Renewals** | Contracts ending soon or recently ended: value, assets, visits done, unpaid amount, renewal status, contact |
| **AMC Profitability** | Invoiced against cost to serve (covered parts at stock valuation + labour hours × internal rate), margin and margin % |
| **Spare Parts Consumption** | Per part: quantity used (covered vs chargeable), visits, stock value issued, amount billed, margin |

The **workspace** has:
- **8 number cards**: open, unassigned, SLA breached, SLA at risk, visits today, resolved this week, active AMCs, AMCs ending this month
- **4 charts**: open tickets by status, by SLA, tickets per day, by category
- shortcuts

**Print formats**:
- **Visit Report**: job sheet with checklist, parts, charges and customer signature
- **AMC Contract**: coverage, equipment, visit and billing plan, signatures
- **Ticket Summary**: with SLA targets against actuals

## Automation

| Schedule | Job |
|---|---|
| Every 10 min | Refresh SLA status of open tickets and fire due escalation levels |
| Hourly | Retry auto-assignment for tickets nobody could take on arrival |
| Daily | Expire ended contracts, and refresh asset coverage (including warranty expiry) |
| Daily | Create preventive visits for plan dates within the lead time, assigning a technician with capacity that day |
| Daily | Mark visits still not started a day after their date as Missed |
| Daily | Raise AMC instalment invoices before their due date |
| Daily | Renewal reminders: at the alert window, 7 days before, and on the last day |
| Daily | Close resolved tickets after N days without a customer reply |

Each record is processed and committed separately, so one failure never stops a run. Emails are only sent when an outgoing email account exists. Desk notifications and realtime alerts always work.

## ERPNext integration

| ERPNext | How it is used |
|---|---|
| **Customer, Contact, Address** | Asset and ticket owners, site details, portal logins |
| **Item** | Equipment models on installed assets, spare parts, service items for invoicing |
| **Territory** (tree) | Technician coverage areas, including child territories |
| **Holiday List** | Excluded from business-hours SLAs (settings or the company default) |
| **Warehouse + Stock Entry** | Material Issue from the technician's van warehouse when a visit completes. Cancelled with the visit |
| **Sales Invoice** | Chargeable visit (parts, labour, call-out) and AMC instalments. Draft or auto-submitted, with taxes from a template |
| **Customer / Item dashboards** | Gain a *Field Service* section (`override_doctype_dashboards`) |
| **Customer form** | Field Service buttons, including **Invite to Service Portal** (`doctype_js`) |

The links stay consistent in both directions:
- Cancelling an invoice frees the visit or instalment so it can be invoiced again.
- A visit can't be cancelled while its invoice is submitted.
- A contract can't be cancelled while it has submitted invoices.

## Running tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app service_desk_pro
```

The suite covers:
- **`tests/test_calculations.py`**: business hours across weekends and holidays, SLA states, escalation ordering, priority and status rules, technician ranking (skill, territory, capacity, Best Match, Round Robin, Least Busy, daily visit capacity), AMC visit dates, billing plans and coverage. These are pure functions, with no database needed.
- **Service Ticket**: 24x7 deadlines, category priority and auto-assignment with ToDo, the pause pushing the deadline, resolution and status rules, escalation reassigning and logging.
- **AMC Contract**: plan generation, the overlap guard, coverage and SLA flowing to tickets, preventive visit creation.
- **Service Visit** (needs an ERPNext company with a warehouse): stock issue and invoice for a chargeable visit, Comprehensive AMC covering everything, the mandatory checklist.

## Project structure

```
service_desk_pro/
├── service_desk_pro/
│   ├── hooks.py                  # permissions, ERPNext doc events, dashboards, scheduler, portal
│   ├── install.py                # roles, read access, starter data, SLA policies, custom fields
│   ├── api.py                    # customer portal, dispatch board, Customer-form invite
│   ├── tasks.py                  # SLA job, auto-assign retry, AMC visits/invoices/renewals, auto-close
│   ├── utils/
│   │   ├── calculations.py       # pure rules: business hours, SLA, ranking, AMC plans, coverage (unit tested)
│   │   ├── sla.py                # deadlines, pause/resume, status, escalation
│   │   ├── assignment.py         # technician facts from the DB + ToDo/notification sync
│   │   ├── coverage.py           # AMC / warranty / chargeable per asset and date
│   │   ├── stock.py              # Material Issue Stock Entries for spare parts
│   │   ├── billing.py            # Sales Invoices + invoice hooks
│   │   ├── permissions.py        # technician and customer row-level security
│   │   └── notify.py             # desk notifications, realtime pop-ups, email
│   ├── service_setup/            # settings, skills, categories, technicians, SLA policies, checklists
│   ├── service_contracts/        # installed assets, AMC contracts
│   ├── service_tickets/          # tickets, feedback, Dispatch Board page, workspace
│   ├── field_service/            # service visits
│   ├── overrides/dashboards.py   # Customer / Item dashboard additions
│   ├── www/                      # /service-requests, /service-request, /my-equipment
│   └── tests/
├── pyproject.toml
└── README.md
```

## Technical highlights

- **A business-hours SLA engine** with holidays, pauses that push deadlines, and escalation that catches up after missed runs. It is all pure functions with unit tests.
- **Explainable dispatch**: every assignment stores why that technician was chosen, and the dispatcher sees why others were excluded.
- **Realtime desk**: a pop-up on assignment or escalation (`publish_realtime` to the user), and a Dispatch Board that refreshes on `list_update` events.
- **Deep but safe ERPNext integration**:
  - Stock Entries and Sales Invoices with traceability custom fields
  - invoice hooks that extend `ignore_linked_doctypes` instead of fighting ERPNext's own cancel flow
  - dashboard overrides and a `doctype_js` extension on Customer
  - tax rows copied from the template, so a technician completing a visit never needs rights on tax templates
- **Version-checked**: DocType, module and report names, ERPNext link targets and the APIs used were verified against ERPNext and HRMS v14, v15 and v16 source.
- **Works on first install**:
  - installs before ERPNext's setup wizard
  - email is optional
  - invoicing failures never undo a completed visit
  - every scheduled job runs and commits per record

## Roadmap

- [ ] Serialized / batch spare parts (Serial and Batch Bundle)
- [ ] Mobile technician app (offline checklist, photo capture)
- [ ] Warranty claims back to the manufacturer
- [ ] Route planning for the day's visits
- [ ] Customer-specific SLA overrides and service credits on breach

## Screenshots

_Add screenshots of the Dispatch Board, a ticket with its SLA headline, the visit job sheet PDF and the customer portal here._

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, code style and how to run the tests, and use the [issue forms](https://github.com/usama425/service_desk_pro/issues/new/choose) to report a bug or request a feature.

Security problems should be reported privately as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [license.txt](license.txt).
