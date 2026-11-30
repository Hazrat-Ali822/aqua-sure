"""Builds AQUA_SURE_SRS_v1.1.pdf (Software Requirements Specification)."""
import os

from aqua_pdf import SpecDocument

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "AQUA_SURE_SRS_v1.1.pdf")

d = SpecDocument(OUT, "AQUA SURE Software Requirements Specification v1.1", "Software Requirements Specification")

d.title_page(
    "Software Requirements Specification",
    "Manufacturing, Bottling, Sales, Delivery, Inventory & Accounting ERP",
    [
        ("Document", "SRS"),
        ("Version", "1.1 | 30 November 2026"),
        ("Currency", "PKR"),
        ("Platform", "Responsive Web Application"),
    ],
    "Prepared as a build-ready baseline. Items requiring owner, accountant, or regulatory confirmation are "
    "explicitly marked as decisions to finalize.",
)

# ---------------------------------------------------------------- Document control
d.h1("Document Control")
d.table(["Field", "Details"], [
    ["Product", "AQUA SURE Business Management System"],
    ["Document purpose", "Define business scope, functional requirements, workflows, rules, non-functional "
     "requirements, and acceptance criteria."],
    ["Target users", "Owner / Admin, production supervisor, storekeeper, purchasing officer, sales staff, "
     "salesman, driver, accountant, HR/payroll officer."],
    ["Initial deployment scope", "One company, one warehouse initially, multiple warehouses supported by the data "
     "model; PKR currency."],
    ["Status", "Baseline specification — confirm policy decisions before production rollout."],
], [0.3, 0.7])

d.h2("Revision History")
d.table(["Version", "Date", "Changes"], [
    ["1.0", "30 November 2026", "Baseline specification."],
    ["1.1", "30 November 2026",
     "Added salesman load and end-of-day settlement: stock held by each salesman (vehicle stock), customer-wise "
     "route drops and spot sales, empty-bottle and cash reconciliation, salesman shortages, and proof of delivery. "
     "New section 5.11 (FR-065 to FR-080), workflow 6.6, BR-011 to BR-015, and AT-13 to AT-19. Updated roles, "
     "objectives, reporting, open decisions, delivery plan, and app boundaries."],
], [0.1, 0.2, 0.7])

# ---------------------------------------------------------------- 1-3
d.h1("1. Executive Summary")
d.p("AQUA SURE requires an integrated web-based ERP to manage the complete operating cycle of a medium-sized "
    "pure-water business: procurement of raw materials and packaging, production and quality checks, finished-goods "
    "inventory, direct and salesman-led sales, salesman route loads and end-of-day settlement, invoicing and "
    "collections, delivery dispatch and reconciliation, returnable bottle/container tracking, employee "
    "compensation, commissions, expenses, and double-entry accounting. The system must provide traceable records "
    "from source transaction through stock and financial ledgers to management reports.")

d.h1("2. Business Objectives")
d.bullets([
    "Control raw-material, packaging, work-in-process where required, and finished-product stock.",
    "Record production batches, recipe consumption, accepted output, rejected output, and quality results.",
    "Support configurable product sizes, packaging types, returnable and non-returnable products, and price lists.",
    "Manage direct sales and salesman-based sales with customer balances, credit limits, invoices, collections, "
    "and returns.",
    "Track the stock issued to each salesman, what was delivered to which customer, what came back, the empty "
    "bottles collected, and the cash handed over, through a daily load and end-of-day settlement.",
    "Plan deliveries using company-owned and employee/personal vehicles, with dispatch and delivery reconciliation.",
    "Track customer-held returnable containers and refundable deposits independently from water-product inventory.",
    "Calculate salary, commission, bonuses, allowances, overtime, and deductions using configurable rules.",
    "Produce reliable profit and loss, balance sheet, cash/bank, stock valuation, customer ageing, supplier ageing, "
    "and operational reports.",
])

d.h1("3. Scope")
d.h2("3.1 In Scope")
d.bullets([
    "Responsive browser-based application for desktop, tablet, and mobile.",
    "Role-based access control, user management, audit history, and approval workflows.",
    "Master data for products, variants/sizes, units, raw materials, suppliers, customers, employees, vehicles, "
    "warehouses, and chart of accounts.",
    "Purchasing, receiving, production, quality, stock movement, sales, invoicing, payment allocation, returns, "
    "deliveries, salesman loads and settlements, containers, commission, payroll, expenses, and accounting.",
    "Operational dashboards and downloadable reports.",
])
d.h2("3.2 Out of Scope for Initial Release")
d.bullets([
    "Native Android/iOS applications; the first release is a responsive web application.",
    "Multi-company consolidation, multi-currency accounting, and international tax automation.",
    "GPS fleet tracking, route optimization, e-commerce storefront, and customer self-service portal unless "
    "separately approved.",
    "Automated regulatory certification or laboratory-device integrations unless specified and validated.",
])

# ---------------------------------------------------------------- 4
d.h1("4. Stakeholders and User Roles")
d.table(["Role", "Typical permissions / responsibilities"], [
    ["Owner / System Admin", "Full configuration, users, approvals, financial visibility, reports, and audit review."],
    ["Production Supervisor", "Recipes, production planning, batch execution, consumption, output, and quality workflow."],
    ["Storekeeper", "Goods receipt, warehouse transfers, stock counts, dispatch, salesman load issue and load-return "
     "count, and stock visibility."],
    ["Purchasing Officer", "Supplier records, purchase orders, receipts, and purchase reporting."],
    ["Sales Officer", "Customers, orders, invoices, collections, returns, and assigned sales activity."],
    ["Salesman", "Assigned customers/orders, daily load acceptance, route and spot sales, empty-bottle exchange, "
     "collection entry where permitted, end-of-day return, and commission visibility."],
    ["Driver / Delivery Staff", "Assigned deliveries, dispatched quantities, delivered/returned/undelivered "
     "quantities, proof of delivery."],
    ["Accountant", "Payments, allocations, salesman cash handover and settlement verification, expenses, journal "
     "review/posting, reconciliations, and financial reports."],
    ["HR / Payroll Officer", "Employee records, attendance, salary structures, commission review, shortage "
     "recoveries, payroll preparation."],
    ["Auditor / Read-only", "Read-only access to authorized operational, financial, and audit records."],
], [0.22, 0.78])

# ---------------------------------------------------------------- 5
d.h1("5. Functional Requirements")
d.h2("5.1 Identity, Security and Administration")
d.bullets([
    "FR-001: The system shall use a custom user model from the first database migration.",
    "FR-002: Administrators shall create users, assign roles, activate/deactivate accounts, and reset access.",
    "FR-003: Permissions shall be enforced server-side at module, record, and action level; hiding a menu is not "
    "sufficient security.",
    "FR-004: Sensitive actions (posting, approval, reversal, payroll payment, period close) shall record actor and "
    "timestamp.",
    "FR-005: The system shall maintain audit logs for create, update, approve, post, reverse, and "
    "delete/deactivate actions.",
])
d.h2("5.2 Product, Variant and Pricing Management")
d.bullets([
    "FR-006: Products shall support configurable variants such as different bottle capacities/sizes and packaging "
    "formats; sizes shall not be hardcoded.",
    "FR-007: A variant shall have a unique SKU and optionally a barcode, capacity/unit, packaging type, and "
    "returnable-container flag.",
    "FR-008: Units and unit conversions shall be configurable with precision rules; incompatible unit conversions "
    "shall be rejected.",
    "FR-009: The system shall support effective-dated price records for retail, wholesale, distributor, or "
    "customer-specific price types.",
    "FR-010: Sales and invoice lines shall preserve the price applied at transaction time, even if the master price "
    "changes later.",
])
d.h2("5.3 Purchasing and Supplier Management")
d.bullets([
    "FR-011: Users shall maintain suppliers, terms, contacts, tax identifiers, and opening balances.",
    "FR-012: Purchase orders shall support multiple raw-material/packaging lines, discounts, taxes, expected dates, "
    "and approval status.",
    "FR-013: Goods receipts shall support partial deliveries, rejected quantities, warehouse assignment, and "
    "reference to the purchase order.",
    "FR-014: Accepted receipt quantities shall create stock ledger entries; rejected quantities shall not enter "
    "available stock.",
    "FR-015: Supplier invoices/payments and outstanding balances shall be traceable to purchase documents.",
])
d.h2("5.4 Production and Quality")
d.bullets([
    "FR-016: Authorized users shall create versioned recipes/BOMs for each finished-product variant.",
    "FR-017: A production batch shall capture planned output, actual material consumption, accepted output, "
    "rejected output, responsible supervisor, and timestamps.",
    "FR-018: The batch shall use the approved recipe version effective at production time; historical batches shall "
    "retain that version.",
    "FR-019: The system shall validate material availability and reserve/consume stock according to the approved "
    "workflow.",
    "FR-020: Only accepted output shall be added to saleable finished-goods inventory.",
    "FR-021: Quality checks shall capture configurable parameters (for example pH, TDS, microbiological test "
    "results), measured value, unit, reference limits/criteria, result, checker, and timestamp.",
    "FR-022: Quality limits must be configured from applicable legal, regulatory, and laboratory requirements; the "
    "software shall not assume or invent standards.",
])
d.h2("5.5 Inventory and Warehouses")
d.bullets([
    "FR-023: The system shall support one warehouse at launch and multiple warehouses without schema redesign.",
    "FR-024: All stock changes shall be represented by a source-linked stock movement and movement lines.",
    "FR-025: Stock shall distinguish on-hand, reserved, and available quantities.",
    "FR-026: Negative available stock shall be blocked by default; any exception requires an explicitly authorized "
    "policy.",
    "FR-027: Posted stock movements shall be immutable; corrections shall use reversal/adjustment movements.",
    "FR-028: Stock balances shall be transactionally maintained projections; the movement ledger remains the audit "
    "source of truth.",
    "FR-029: The system shall support stock counts, adjustments, transfers, minimum-stock alerts, and stock "
    "valuation.",
])
d.h2("5.6 Customers, Sales, Invoicing and Payments")
d.bullets([
    "FR-030: Customer profiles shall include type, contacts, delivery addresses, credit limit, payment terms, "
    "opening balance, and assigned salesman where applicable.",
    "FR-031: Sales shall support direct and salesman channels; salesman assignment shall be optional for direct "
    "sales.",
    "FR-032: Sales orders shall support multiple product variants, quantity, unit price, discount, tax, delivery "
    "address, and status.",
    "FR-033: Invoices shall snapshot item price and cost information for historical gross-profit reporting.",
    "FR-034: Credit sales shall create customer receivables; cash sales shall record payment and allocation "
    "separately from revenue recognition.",
    "FR-035: Payments shall support partial allocation across invoices; unapplied amounts shall remain as "
    "customer/supplier advances.",
    "FR-036: Returns shall reference original invoice lines, record returned quantity and condition, and apply "
    "approved stock/financial adjustments.",
    "FR-037: Customer credit-limit breaches shall be flagged and blocked or routed for approval according to "
    "configurable policy.",
])
d.h2("5.7 Delivery, Vehicles and Reconciliation")
d.bullets([
    "FR-038: The system shall manage company-owned and personal/employee vehicles, vehicle capacity, registration, "
    "ownership, and active status.",
    "FR-039: Deliveries shall record driver, vehicle, route/area, planned date, dispatch time, and delivery status.",
    "FR-040: Delivery lines shall reconcile dispatched quantity into delivered, returned, and undelivered "
    "quantities; the sum must equal dispatched quantity.",
    "FR-041: Split deliveries and partial fulfilment shall be supported where an order is fulfilled across multiple "
    "trips.",
    "FR-042: Vehicle fuel, maintenance, and personal-vehicle reimbursement policies shall be configurable after "
    "owner approval.",
])
d.h2("5.8 Returnable Containers / Empty Bottles")
d.bullets([
    "FR-043: Returnable-container balances shall be tracked separately from water-product inventory.",
    "FR-044: Container transactions shall support issue to customer, return, damage, loss, deposit receipt/refund, "
    "and authorized adjustment.",
    "FR-045: The system shall support quantity-based tracking initially and optional serial-number tracking for "
    "individual containers.",
    "FR-046: Customer container balances shall be visible on statements and delivery screens.",
    "FR-047: Refundable security deposits, where used, shall be recorded as liabilities rather than sales revenue.",
])
d.h2("5.9 Employees, Commission and Payroll")
d.bullets([
    "FR-048: Employee records shall include employment status, role/designation, joining date, salary structure, "
    "and optional linked login.",
    "FR-049: Attendance, leave, overtime, salary advances, and payroll periods shall be supported.",
    "FR-050: Compensation shall support basic salary, allowances, commission, bonus, overtime, and deductions.",
    "FR-051: Commission plans shall be effective-dated and support configurable bases: invoice value, collected "
    "amount, delivered quantity, product quantity, or gross profit.",
    "FR-052: Commission rules shall support percentage, fixed amount, tiered rates, product-specific rules, target "
    "bonuses, priority, and eligibility limits.",
    "FR-053: Commission calculations shall preserve the source transactions, applied rule, basis, rate, and "
    "computed amount.",
    "FR-054: Returns, cancellations, and credit notes shall trigger commission adjustment/reversal according to the "
    "approved policy.",
    "FR-055: Approved payroll shall not be silently recalculated; corrections shall use controlled adjustment "
    "records.",
    "FR-056: Duplicate payroll payment shall be prevented.",
])
d.h2("5.10 Accounting, Expenses and Financial Reporting")
d.bullets([
    "FR-057: The system shall maintain a configurable chart of accounts with assets, liabilities, equity, revenue, "
    "and expense accounts.",
    "FR-058: Posted journal entries shall be double-entry and balanced; total debits must equal total credits.",
    "FR-059: Posted journals shall not be deleted or edited; corrections shall be made through reversal entries.",
    "FR-060: Accounting periods shall support open, closed, and controlled reopening states.",
    "FR-061: Sales, purchases, inventory, production, payments, payroll, containers/deposits, and expenses shall "
    "generate traceable accounting entries according to approved posting rules.",
    "FR-062: Unpaid expenses shall create payables; they shall not be incorrectly recorded as cash paid.",
    "FR-063: Reports shall include profit and loss, balance sheet, trial balance, cash/bank, receivables/payables "
    "ageing, sales, purchases, stock valuation, production, delivery, and commission/payroll summaries.",
    "FR-064: PKR shall be the only transaction currency in the initial release.",
])
d.h2("5.11 Salesman Load, Route Sales and End-of-Day Settlement")
d.p("This section covers stock that leaves the warehouse with a salesman and is sold on the route. For every load "
    "the system must answer: how much was given to the salesman, which customer received how much, what came back, "
    "which empty bottles were collected, and how much cash was handed over.")
d.bullets([
    "FR-065: Each vehicle or salesman used for route sales shall have a vehicle stock location (a warehouse of type "
    "“vehicle”) linked to the vehicle and the responsible employee, so stock in a salesman’s custody "
    "is visible in stock balances at all times.",
    "FR-066: A salesman load (load sheet) shall record a unique load number, load date, salesman, driver, vehicle, "
    "source warehouse, vehicle stock location, route/area, issuing storekeeper, salesman acceptance time, and "
    "dispatch time.",
    "FR-067: Issuing a load shall post a stock transfer from the source warehouse to the vehicle stock location for "
    "each product variant and quantity. Mid-day top-ups shall be posted as additional transfers on the same load.",
    "FR-068: A salesman and a vehicle stock location shall have at most one open load at a time unless an "
    "authorized exception is recorded.",
    "FR-069: Every customer drop on the route shall be recorded as a delivery linked to the load and the customer, "
    "with quantities per product variant, so the system shows which customer received how much from which load. "
    "Quantities not delivered stay in the vehicle stock location.",
    "FR-070: Route sales shall support pre-booked sales orders and spot sales without a prior order. A spot sale "
    "shall create a cash or credit invoice for a registered customer or a configured walk-in customer account and "
    "reduce stock from the vehicle stock location.",
    "FR-071: Route credit sales shall follow the customer credit-limit policy (FR-037); route prices and discounts "
    "shall follow the active price list and the salesman’s approved discount limit.",
    "FR-072: Payments collected on the route (cash sales, collections against earlier invoices, and container "
    "deposits) shall record the collecting employee, the load, and the payment method.",
    "FR-073: At each drop the salesman shall record full returnable bottles given and empty bottles collected, "
    "updating the customer’s container balance (FR-043 to FR-046).",
    "FR-074: Each drop shall record proof of delivery: receiver name, delivery time, and an optional signature or "
    "photo.",
    "FR-075: On return, the storekeeper shall count and record, for each product variant on the load, good stock "
    "returned, damaged quantity, and short (missing) quantity; and for each container type, empty bottles returned, "
    "damaged, and short. Sold quantity and empties collected shall be derived from posted drops, not typed "
    "manually.",
    "FR-076: A load shall be settled only when every route drop is posted and, for each product variant, loaded = "
    "sold + returned + damaged + short, and, for each container type, empties collected = empties returned + "
    "damaged + short.",
    "FR-077: The settlement shall calculate expected cash as cash collected on the load (cash sales, collections, "
    "and deposits) minus approved route expenses and refunds paid, compare it with the cash handed over, and record "
    "any shortage or excess. Non-cash receipts (bank transfer, mobile wallet) shall be verified separately and "
    "excluded from the cash handover.",
    "FR-078: On settlement, returned good stock shall be transferred back to the source warehouse, damaged stock "
    "shall be moved to a damaged-stock location or written off according to policy, and short quantities shall be "
    "recorded as salesman shortages.",
    "FR-079: Stock, container, and cash shortages shall be recorded against the salesman, valued according to the "
    "approved policy, and recovered through payroll deduction, waived with approval, or written off, with "
    "traceability to the load and settlement.",
    "FR-080: Settlement shall be approved by the storekeeper for stock and empties, and by the accountant or cashier "
    "for cash. An approved settlement locks the load; later corrections use adjustment records.",
])

# ---------------------------------------------------------------- 6
d.h1("6. Core Business Workflows")
d.h2("6.1 Purchase to Stock")
d.bullets(["Create/approve purchase order → receive goods (possibly partial) → inspect and accept/reject "
           "→ post receipt → update stock ledger and valuation → record supplier invoice/payable "
           "→ allocate supplier payment."])
d.h2("6.2 Production to Finished Goods")
d.bullets(["Select approved recipe version → create batch → check/reserve inputs → record actual "
           "consumption → perform quality checks → record accepted/rejected output → post consumption "
           "and output movements → calculate batch cost."])
d.h2("6.3 Order to Cash and Delivery")
d.bullets(["Create customer order → validate price/credit/stock → reserve stock if policy enabled → "
           "create invoice → record payment or receivable → dispatch delivery → record "
           "delivered/returned/undelivered quantities → reconcile containers → post collection and "
           "commission events."])
d.h2("6.4 Commission to Payroll")
d.bullets(["Assign effective-dated commission plan → identify eligible source transactions → calculate by "
           "configured basis/rule → review exceptions and reversals → approve commission → include in "
           "payroll period → approve payroll → record payment."])
d.h2("6.5 Expense to Financial Statements")
d.bullets(["Create expense with category and supporting document → approve → if unpaid, recognize "
           "payable; if paid, record cash/bank settlement → post balanced journal → include in financial "
           "statements."])
d.h2("6.6 Salesman Load to Settlement")
d.bullets(["Create load sheet → storekeeper issues stock to the vehicle stock location → salesman accepts "
           "load → on the route, record each customer drop (pre-booked or spot sale) with bottles given, "
           "empties collected, payment collected, and proof of delivery → return to warehouse → "
           "storekeeper counts good returns, damaged stock, and empties → system derives sold quantity, "
           "empties collected, and expected cash → cashier receives cash → differences are recorded as "
           "salesman shortages → approve settlement → post return, damage, shortage, and cash entries "
           "→ close load."])
d.lead("Example stock settlement for one load of 19-litre bottles:")
d.table(["Line", "Quantity", "Meaning"], [
    ["Loaded (morning issue + top-ups)", "200", "Transferred from the main warehouse to the vehicle stock location."],
    ["Sold / delivered", "170", "Sum of posted drops to 12 customers on this load, customer by customer."],
    ["Returned good", "25", "Counted on return and transferred back to the main warehouse."],
    ["Damaged", "3", "Moved to damaged stock or written off per policy."],
    ["Short", "2", "Recorded as a salesman stock shortage."],
    ["Check", "170 + 25 + 3 + 2 = 200", "Settlement is allowed only when the total equals the loaded quantity."],
], [0.3, 0.2, 0.5])
d.lead("Example cash settlement for the same load:")
d.table(["Line", "Amount (PKR)", "Meaning"], [
    ["Cash sales on route", "25,500", "Spot and pre-booked sales paid in cash."],
    ["Collections of earlier balances", "12,000", "Cash received against older invoices."],
    ["Container deposits received", "1,000", "Refundable deposits, held as a liability."],
    ["Approved route expense (fuel)", "−1,500", "Paid from collected cash against a receipt."],
    ["Expected cash", "37,000", "25,500 + 12,000 + 1,000 − 1,500"],
    ["Cash handed over", "36,500", "Counted by the cashier."],
    ["Difference", "−500", "Recorded as a salesman cash shortage."],
], [0.3, 0.2, 0.5])

# ---------------------------------------------------------------- 7
d.h1("7. Business Rules and Data Integrity")
d.bullets([
    "BR-001: Use decimal numeric fields for quantities, rates, and money; never use binary floating-point for "
    "financial values.",
    "BR-002: Every posted stock/financial transaction must have a unique document number and source reference.",
    "BR-003: Posted records are immutable; use reversal and replacement rather than destructive edits.",
    "BR-004: Use database transactions and row-level locking for stock, payment, and accounting posting operations.",
    "BR-005: Maintain effective dates and snapshots for prices, recipes, commission rules, and salary structures.",
    "BR-006: Master records referenced by posted transactions shall be deactivated, not hard-deleted.",
    "BR-007: Apply timezone-aware timestamps and retain created_by/updated_by where relevant.",
    "BR-008: Separate container quantities and deposits from finished-water inventory and revenue.",
    "BR-009: All journal postings must balance and all delivery quantity reconciliations must pass validation.",
    "BR-010: Define tax treatment, costing policy, deposit policy, and commission trigger before production go-live.",
    "BR-011: For every load and product variant, loaded = sold + returned + damaged + short; for every container "
    "type, empties collected = returned + damaged + short.",
    "BR-012: Stock in a vehicle stock location remains company inventory until delivered; it is never treated as "
    "sold when a load is issued.",
    "BR-013: Sold quantity, empties collected, and expected cash on a load are calculated from posted transactions; "
    "they cannot be entered manually.",
    "BR-014: Cash collected on the route is held as salesman cash in hand until the handover is recorded.",
    "BR-015: Salesman shortages, recoveries, and waivers require approval and keep a full audit trail.",
])

# ---------------------------------------------------------------- 8
d.h1("8. Non-Functional Requirements")
d.table(["Area", "Requirement"], [
    ["Usability", "Responsive interface for desktop, tablet, and mobile; clear validation and confirmation for "
     "sensitive actions."],
    ["Performance", "Common list/detail screens should normally respond within 2 seconds under expected business "
     "load; heavy reports may run asynchronously."],
    ["Security", "HTTPS, secure password hashing, least-privilege RBAC, CSRF protection, input validation, secure "
     "session handling, and secrets outside source code."],
    ["Reliability", "Use PostgreSQL transactions for critical workflows; prevent duplicate posting and duplicate "
     "payment."],
    ["Auditability", "Trace user, time, source document, approval, and reversal for posted records."],
    ["Backup & recovery", "Automated database and media backups; define retention and recovery objectives; test "
     "restoration periodically."],
    ["Maintainability", "Modular Django application, service-layer business logic, documented APIs, migrations, "
     "automated tests."],
    ["Scalability", "One warehouse at launch; schema supports more warehouses and increasing transaction volumes."],
    ["Localization", "PKR formatting, configurable date display, Asia/Karachi timezone, English UI initially unless "
     "otherwise requested."],
], [0.2, 0.8])

# ---------------------------------------------------------------- 9
d.h1("9. Reporting Requirements")
d.bullets([
    "Daily sales by product variant, channel, customer, and salesman.",
    "Production batches, yield, raw-material consumption, rejects, and quality exceptions.",
    "Warehouse stock on hand, reserved, available, movement history, stock valuation, and reorder alerts.",
    "Customer ledger, invoice ageing, collections, advances, and credit-limit status.",
    "Delivery performance, driver/vehicle utilization, short deliveries, and container balances.",
    "Daily load sheet and settlement per salesman: loaded, sold, returned, damaged, short, empties, and cash.",
    "Customer-wise route sales per load: which customer received how much, at what price, and whether paid or on "
    "credit.",
    "Stock currently in each vehicle / salesman’s custody.",
    "Salesman cash collected versus handed over, and salesman shortage ledger with recoveries and waivers.",
    "Salesman commission detail with rule/source drill-down; payroll register and employee cost.",
    "Supplier balances, purchase history, and payment ageing.",
    "Trial balance, profit and loss, balance sheet, cash/bank, expenses, and gross margin.",
])

# ---------------------------------------------------------------- 10
d.h1("10. Acceptance Criteria and Test Scenarios")
d.table(["ID", "Acceptance test / expected result"], [
    ["AT-01", "Receive a partial purchase: only accepted quantity enters stock and receipt remains linked to purchase "
     "order."],
    ["AT-02", "Complete a production batch: actual consumption is posted; accepted output enters finished stock; "
     "rejected output does not."],
    ["AT-03", "Attempt to sell more than available stock: system blocks or routes through explicitly authorized "
     "exception."],
    ["AT-04", "Create a credit invoice: customer receivable is created; no cash receipt is falsely recorded."],
    ["AT-05", "Apply partial payment: invoice balance reduces and unapplied payment balance remains available."],
    ["AT-06", "Post delivery quantities: delivered + returned + undelivered equals dispatched."],
    ["AT-07", "Issue and return empty bottles: customer container balance updates independently from water stock."],
    ["AT-08", "Calculate commission: source, rule, basis, rate, and amount can be audited; return reversal is "
     "reflected."],
    ["AT-09", "Post a journal with unequal debits and credits: system rejects posting."],
    ["AT-10", "Attempt to edit a posted journal or stock movement: system rejects; reversal workflow is available."],
    ["AT-11", "Run P&L for a period: figures reconcile to posted ledger entries and approved costing policy."],
    ["AT-12", "Run concurrent sales against the last available units: overselling is prevented using PostgreSQL "
     "locking."],
    ["AT-13", "Issue a load of 200 units: main warehouse stock decreases by 200, the vehicle stock location increases "
     "by 200, and total company stock is unchanged."],
    ["AT-14", "Record drops to 12 customers totalling 170 units, including one spot sale without a sales order: each "
     "drop and invoice is linked to the load and the customer; vehicle stock becomes 30."],
    ["AT-15", "Return 25 good, 3 damaged, and 2 short: settlement is accepted because 170 + 25 + 3 + 2 = 200; good "
     "stock returns to the main warehouse and 2 units are recorded as a salesman shortage."],
    ["AT-16", "Enter return counts that do not add up to the loaded quantity: the system rejects the settlement."],
    ["AT-17", "Expected cash is PKR 37,000 and cash handed over is PKR 36,500: a PKR 500 cash shortage is recorded "
     "against the salesman and posted to employee receivable."],
    ["AT-18", "Collect empties at each drop: customer container balances update, and empties collected reconcile to "
     "empties returned + damaged + short."],
    ["AT-19", "Open a second load for a salesman who has an open load, or close a load with an unposted drop: the "
     "system rejects both."],
], [0.1, 0.9])

# ---------------------------------------------------------------- 11
d.h1("11. Assumptions, Dependencies and Open Decisions")
d.bullets([
    "Initial release is single-company, PKR-only, responsive web, with one active warehouse; multiple warehouses are "
    "supported structurally.",
    "Django, Django REST Framework, PostgreSQL, and a modular-monolith deployment are the recommended baseline.",
    "Confirm whether empty bottles are quantity-tracked only or individually serialized; schema supports both.",
    "Confirm whether customers pay refundable security deposits and how refunds/forfeitures are handled.",
    "Approve company vs personal vehicle fuel, maintenance, mileage, and reimbursement rules.",
    "Define commission trigger precedence and whether invoice, delivery, and collection commissions may coexist or "
    "must be mutually exclusive.",
    "Confirm tax registrations, applicable tax rates, invoice requirements, and accountant-approved posting rules.",
    "Confirm whether manufacturing overhead (labour, electricity, filtration, depreciation, etc.) is included in "
    "batch cost and how it is allocated.",
    "Confirm costing policy. Perpetual weighted-average costing is proposed for initial implementation, subject to "
    "accountant approval.",
    "Decide whether stock may stay in a vehicle overnight or every load must be fully returned and settled the same "
    "day.",
    "Approve the salesman shortage policy: valuation (cost or selling price), payroll recovery limits, and who may "
    "waive a shortage.",
    "Decide whether salesmen may pay route expenses (fuel, tolls) from collected cash, and set salesman discount and "
    "credit authority on the route.",
    "Decide whether walk-in spot sales use one walk-in customer account or require customer registration.",
    "Route entry uses the responsive web application and needs connectivity; confirm whether offline entry is "
    "required (separate scope item).",
])

# ---------------------------------------------------------------- 12-13
d.h1("12. Recommended Delivery Plan")
d.table(["Sprint", "Scope", "Exit condition"], [
    ["1", "Django foundation, PostgreSQL, custom user, authentication, RBAC, audit foundation, dashboard shell.",
     "Secure login, roles, permissions, migration baseline, CI tests."],
    ["2", "Master data: units, products/variants, materials, suppliers, customers, employees, vehicles, warehouses.",
     "Validated CRUD, unique codes, effective-dated prices."],
    ["3", "Purchasing, goods receipt, inventory ledger, production, recipes, quality checks.",
     "Purchase-to-stock and production-to-stock integration tests pass."],
    ["4", "Sales, invoices, payments, returns, deliveries, container ledger, salesman loads, route sales, and "
     "settlement.",
     "Order-to-cash, delivery, container, and load-to-settlement reconciliation tests pass."],
    ["5", "Commission, payroll, expenses, accounting and P&L.",
     "Balanced postings, payroll controls and financial reconciliation pass."],
    ["6", "Reports, audit review, security/performance testing, deployment and restore drill.",
     "UAT sign-off, backup restore verified, production checklist complete."],
], [0.1, 0.45, 0.45])

d.h1("13. Recommended Technology Architecture")
d.bullets([
    "Backend: Django + Django REST Framework, organized as a modular monolith with domain-specific apps.",
    "Database: PostgreSQL; use constraints, indexes, transactions, and row-level locking for critical operations.",
    "Frontend: responsive server-rendered UI or a separately built SPA; choose one approach before Sprint 1 to avoid "
    "duplicated UI work.",
    "Background work: task queue for large reports, scheduled backups, alerts, and asynchronous notifications if "
    "operational volume requires it.",
    "Deployment: Linux VPS, Nginx, Gunicorn, HTTPS, environment-based secrets, monitored logs, and automated "
    "backups.",
])

d.h1("Appendix A — Suggested Django App Boundaries")
d.p("accounts, employees, catalog, materials, suppliers, purchases, production, inventory, customers, sales, payments, "
    "delivery, route_sales, containers, commission, payroll, accounting, expenses, reports, audit, notifications. "
    "Each app owns its domain models; cross-domain posting is performed through explicit service functions, not "
    "circular model-save side effects.")

d.h1("Appendix B — Specification Status")
d.p("This SRS is a detailed baseline for estimation and implementation. It is not a substitute for tax, legal, "
    "food-safety, water-quality, or accounting advice. The open decisions in Section 11 must be approved before the "
    "related modules are finalized.")

if __name__ == "__main__":
    print(d.build())
