"""Builds AQUA_SURE_Database_Schema_ERD_v1.1.pdf (Database Design Specification)."""
import os

from reportlab.platypus import Spacer

from aqua_pdf import SpecDocument

OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "AQUA_SURE_Database_Schema_ERD_v1.1.pdf"
)
CAT = [0.21, 0.43, 0.36]  # column widths for the entity catalog tables

d = SpecDocument(OUT, "AQUA SURE Database Schema & ERD Design v1.1", "Database Design Specification")

d.title_page(
    "Database Schema & ERD Design",
    "Logical data model, entities, relationships, constraints and posting architecture",
    [
        ("Document", "Database Design Specification"),
        ("Version", "1.1 | 30 November 2026"),
        ("Currency", "PKR"),
        ("Platform", "Responsive Web Application"),
    ],
    "Prepared as a build-ready baseline. Items requiring owner, accountant, or regulatory confirmation are "
    "explicitly marked as decisions to finalize.",
)

d.h1("Revision History")
d.table(["Version", "Date", "Changes"], [
    ["1.0", "30 November 2026", "Baseline logical data model."],
    ["1.1", "30 November 2026",
     "Added the salesman load, route sales, and settlement model: vehicle stock locations, salesman_loads, "
     "salesman_load_items, salesman_load_containers, salesman_settlements, and employee_shortages (section 4.11). "
     "Added route links on deliveries, sales invoices, payments, container transactions, stock movements, and "
     "expenses; spot-sale deliveries without a sales order; proof of delivery; and the matching constraints, "
     "posting rules, and posting services."],
], [0.1, 0.2, 0.7])

# ---------------------------------------------------------------- 1
d.h1("1. Database Design Overview")
d.p("Recommended database: PostgreSQL. The schema is designed for a single AQUA SURE company at launch, one warehouse "
    "initially, PKR-only transactions, and future expansion to multiple warehouses. Vehicle stock locations used for "
    "salesman route sales are modelled as warehouses of type vehicle. This is a logical design baseline; exact Django "
    "field declarations and migration details are finalized during implementation.")
d.h2("Design principles")
d.bullets([
    "Use UUID or bigint primary keys consistently; this specification uses generic id notation.",
    "Use Decimal for quantities, unit prices, rates, and money; choose precision appropriate to the unit and PKR.",
    "Use created_at, updated_at, created_by, and status fields where appropriate.",
    "Use PROTECT for master records referenced by posted history; use soft deactivation for master data.",
    "Use explicit service-layer posting functions and database transactions; avoid implicit accounting/inventory "
    "posting from model save hooks.",
    "Posted ledger rows are immutable; correction is performed through reversal/adjustment documents.",
    "Use database constraints for uniqueness, positive quantities, valid date ranges, balanced totals where feasible, "
    "and mutually exclusive foreign-key choices.",
])

# ---------------------------------------------------------------- 2
d.h1("2. High-Level ERD — Business Domains")
d.p("The system is a modular monolith. The following map shows the main domain relationships; the detailed entity "
    "catalog and FK rules follow.")
d.labelled("Identity & HR", "User → UserRole → Role; Employee may link to User. Employee → Attendance, "
           "Leave, Salary Structure, Commission Assignment, Payroll.")
d.labelled("Catalog & Supply", "Product → ProductVariant → ProductPrice; Supplier → Purchase → "
           "PurchaseItem → PurchaseReceipt → ReceiptItem.")
d.labelled("Production", "ProductVariant → Recipe → RecipeItem → RawMaterial; ProductionBatch → "
           "Consumption, QualityCheck and stock movements.")
d.labelled("Inventory", "Warehouse (main, vehicle, or damaged) → StockBalance; StockMovement → "
           "StockMovementLine; lines reference ProductVariant or RawMaterial.")
d.labelled("Sales & Delivery", "Customer → SalesOrder → SalesOrderItem → SalesInvoice → "
           "SalesInvoiceItem; invoice → PaymentAllocation; order or route load → Delivery → "
           "DeliveryItem; delivery uses Vehicle and Employee.")
d.labelled("Route Sales", "Vehicle → vehicle Warehouse; Employee (salesman) → SalesmanLoad → "
           "SalesmanLoadItem and SalesmanLoadContainer; SalesmanLoad → Delivery, SalesInvoice, Payment, "
           "ContainerTransaction; SalesmanLoad → SalesmanSettlement → EmployeeShortage.")
d.labelled("Containers", "Customer + ContainerType → ContainerTransaction; optional serialized "
           "ReturnableContainer.")
d.labelled("Finance", "Account → JournalEntry → JournalEntryLine; operational documents reference "
           "JournalEntry; Expense → JournalEntry; Payroll → JournalEntry.")
d.story.append(Spacer(1, 6))

# ---------------------------------------------------------------- 3
d.h1("3. Entity Relationship Diagram (Mermaid)")
d.p("Paste the following Mermaid ER diagram into a Mermaid-compatible editor to render a visual ERD. The full "
    "field-level catalog is in Section 4.")
d.code("""
erDiagram
USER ||--o{ USER_ROLE : has
ROLE ||--o{ USER_ROLE : assigned
USER o|--o| EMPLOYEE : linked
PRODUCT ||--o{ PRODUCT_VARIANT : has
PRODUCT_VARIANT ||--o{ PRODUCT_PRICE : priced_by
PRODUCT_VARIANT ||--o{ RECIPE : produced_by
RECIPE ||--o{ RECIPE_ITEM : contains
RAW_MATERIAL ||--o{ RECIPE_ITEM : consumed
SUPPLIER ||--o{ PURCHASE : receives_orders
PURCHASE ||--o{ PURCHASE_ITEM : contains
PURCHASE ||--o{ PURCHASE_RECEIPT : received_as
PURCHASE_RECEIPT ||--o{ PURCHASE_RECEIPT_ITEM : contains
WAREHOUSE ||--o{ STOCK_BALANCE : holds
WAREHOUSE ||--o{ STOCK_MOVEMENT : records
STOCK_MOVEMENT ||--o{ STOCK_MOVEMENT_LINE : contains
PRODUCT_VARIANT ||--o{ STOCK_MOVEMENT_LINE : moved
RAW_MATERIAL ||--o{ STOCK_MOVEMENT_LINE : moved
RECIPE ||--o{ PRODUCTION_BATCH : used_by
PRODUCTION_BATCH ||--o{ PRODUCTION_CONSUMPTION : consumes
PRODUCTION_BATCH ||--o{ QUALITY_CHECK : checked
CUSTOMER ||--o{ SALES_ORDER : places
SALES_ORDER ||--o{ SALES_ORDER_ITEM : contains
SALES_ORDER ||--o{ DELIVERY : fulfilled_by
SALES_ORDER ||--o{ SALES_INVOICE : invoiced_as
SALES_INVOICE ||--o{ SALES_INVOICE_ITEM : contains
SALES_INVOICE ||--o{ PAYMENT_ALLOCATION : settled_by
PAYMENT ||--o{ PAYMENT_ALLOCATION : allocated
DELIVERY ||--o{ DELIVERY_ITEM : contains
VEHICLE ||--o{ DELIVERY : assigned
EMPLOYEE ||--o{ DELIVERY : drives
CUSTOMER ||--o{ DELIVERY : receives
CUSTOMER ||--o{ CONTAINER_TRANSACTION : owns_balance
CONTAINER_TYPE ||--o{ CONTAINER_TRANSACTION : type
VEHICLE ||--o| WAREHOUSE : mobile_stock
EMPLOYEE ||--o{ SALESMAN_LOAD : carries
VEHICLE ||--o{ SALESMAN_LOAD : used_for
WAREHOUSE ||--o{ SALESMAN_LOAD : loaded_from
SALESMAN_LOAD ||--o{ SALESMAN_LOAD_ITEM : contains
PRODUCT_VARIANT ||--o{ SALESMAN_LOAD_ITEM : loaded
SALESMAN_LOAD ||--o{ SALESMAN_LOAD_CONTAINER : empties
CONTAINER_TYPE ||--o{ SALESMAN_LOAD_CONTAINER : counted
SALESMAN_LOAD ||--o{ DELIVERY : drops
SALESMAN_LOAD ||--o{ SALES_INVOICE : route_sales
SALESMAN_LOAD ||--o{ PAYMENT : collections
SALESMAN_LOAD ||--o{ CONTAINER_TRANSACTION : bottle_exchange
SALESMAN_LOAD ||--o| SALESMAN_SETTLEMENT : settled_by
SALESMAN_SETTLEMENT ||--o{ EMPLOYEE_SHORTAGE : records
EMPLOYEE ||--o{ EMPLOYEE_SHORTAGE : owes
EMPLOYEE ||--o{ PAYROLL : paid
PAYROLL ||--o{ PAYROLL_ITEM : details
COMMISSION_PLAN ||--o{ COMMISSION_RULE : defines
COMMISSION_CALCULATION ||--o{ COMMISSION_CALCULATION_LINE : details
ACCOUNT ||--o{ JOURNAL_ENTRY_LINE : posted_to
JOURNAL_ENTRY ||--o{ JOURNAL_ENTRY_LINE : contains
EXPENSE ||--o| JOURNAL_ENTRY : posts
""")

# ---------------------------------------------------------------- 4
d.h1("4. Table / Entity Catalog")
d.note("Notation: PK = primary key; FK = foreign key; UQ = unique constraint; nullable fields are marked optional. "
       "Common audit columns are omitted from compact field lists unless they are domain-specific.")
HDR = ["Table", "Important fields", "Relationships / constraints"]

d.h2("4.1 Identity and Access")
d.table(HDR, [
    ["users", "id PK; username UQ; email; phone; password; is_active; is_staff",
     "Django custom user; create before first migration."],
    ["roles", "id PK; code UQ; name; description; is_active", "Role catalogue."],
    ["user_roles", "id PK; user_id FK; role_id FK; assigned_by FK; assigned_at",
     "UQ(user_id, role_id); supports multiple roles."],
    ["permission policies", "Django permissions / groups or explicit role-permission mapping",
     "Enforce permissions server-side; avoid relying only on frontend menus."],
], CAT)

d.h2("4.2 Employees and HR")
d.table(HDR, [
    ["employees", "id PK; employee_code UQ; user_id FK nullable UQ; full_name; phone; email; designation; department; "
     "joining_date; employment_status; basic_salary; salary_frequency", "Optional one-to-one user link."],
    ["attendance_records", "id PK; employee_id FK; work_date; check_in; check_out; status; overtime_minutes; remarks",
     "UQ(employee_id, work_date) unless multiple shifts are required."],
    ["leave_requests", "id PK; employee_id FK; leave_type; start_date; end_date; reason; status; approved_by FK",
     "Validate start_date <= end_date."],
    ["salary_components", "id PK; code UQ; name; component_type; calculation_type; taxable; active",
     "component_type = earning or deduction."],
    ["employee_salary_structures", "id PK; employee_id FK; salary_component_id FK; amount; effective_from; "
     "effective_to", "Validate non-overlapping effective periods per employee/component."],
    ["salary_advances", "id PK; employee_id FK; advance_date; amount; recovered_amount; status; reference",
     "Outstanding = amount - recovered_amount; validate recovered <= amount."],
], CAT)

d.h2("4.3 Product Catalog and Raw Materials")
d.table(HDR, [
    ["units", "id PK; name; symbol UQ; unit_type; decimal_places", "Unit types must be compatible for conversion."],
    ["unit_conversions", "id PK; from_unit_id FK; to_unit_id FK; factor; effective_from; effective_to",
     "factor > 0; avoid contradictory conversion paths."],
    ["product_categories", "id PK; name; parent_id FK nullable; active", "Optional hierarchy."],
    ["products", "id PK; product_code UQ; name; category_id FK; description; active", "Product family/master."],
    ["product_variants", "id PK; product_id FK; SKU UQ; barcode nullable UQ; capacity_value; capacity_unit_id FK; "
     "packaging_type; is_returnable; active; min_stock", "Dynamic size/packaging; no fixed-size columns."],
    ["product_prices", "id PK; product_variant_id FK; price_type; unit_price; effective_from; effective_to; "
     "customer_id FK nullable", "Effective-dated; validate no overlapping active price for same scope."],
    ["raw_material_categories", "id PK; name; active", "Master categories."],
    ["raw_materials", "id PK; material_code UQ; name; category_id FK; unit_id FK; minimum_stock; active",
     "Raw material and packaging consumables."],
], CAT)

d.h2("4.4 Suppliers, Purchases and Receipts")
d.table(HDR, [
    ["suppliers", "id PK; supplier_code UQ; name; phone; email; address; tax_number; payment_terms; opening_balance; "
     "active", "Opening balance must be migrated into opening journal."],
    ["purchases", "id PK; purchase_number UQ; supplier_id FK; order_date; expected_date; warehouse_id FK; subtotal; "
     "discount; tax; total; status; approved_by FK", "Supplier purchase header."],
    ["purchase_items", "id PK; purchase_id FK; raw_material_id FK; ordered_qty; unit_price; discount; tax; "
     "line_total", "Line total must reconcile to header."],
    ["purchase_receipts", "id PK; receipt_number UQ; purchase_id FK; received_at; warehouse_id FK; status; "
     "received_by FK", "Supports multiple partial receipts."],
    ["purchase_receipt_items", "id PK; receipt_id FK; purchase_item_id FK; received_qty; accepted_qty; rejected_qty; "
     "unit_cost", "accepted + rejected = received; accepted quantity posts to stock."],
], CAT)

d.h2("4.5 Production and Quality")
d.table(HDR, [
    ["recipes", "id PK; product_variant_id FK; recipe_code; version; output_qty; output_unit_id FK; effective_from; "
     "effective_to; status", "UQ(product_variant_id, recipe_code, version); approved versions immutable."],
    ["recipe_items", "id PK; recipe_id FK; raw_material_id FK; quantity_required; unit_id FK; wastage_percent",
     "UQ(recipe_id, raw_material_id) if duplicate ingredient lines are disallowed."],
    ["production_batches", "id PK; batch_number UQ; product_variant_id FK; recipe_id FK; warehouse_id FK; "
     "planned_qty; actual_qty; accepted_qty; rejected_qty; started_at; completed_at; status; supervisor_id FK",
     "Recipe version snapshot; accepted + rejected reconciles to actual output."],
    ["production_consumptions", "id PK; batch_id FK; raw_material_id FK; planned_qty; actual_qty; unit_cost; "
     "total_cost", "Actual consumption drives stock and batch cost."],
    ["quality_checks", "id PK; batch_id FK; parameter_code; parameter_name; measured_value; unit; min_value; "
     "max_value; result; checked_by FK; checked_at; remarks",
     "Parameter limits are configurable and approved externally."],
], CAT)

d.h2("4.6 Warehouses and Inventory Ledger")
d.table(HDR, [
    ["warehouses", "id PK; code UQ; name; address; warehouse_type; vehicle_id FK nullable UQ; custodian_employee_id "
     "FK nullable; is_default; active",
     "One active default warehouse at launch; multiple supported. warehouse_type = main, vehicle, or damaged; type "
     "vehicle requires vehicle_id."],
    ["stock_balances", "id PK; warehouse_id FK; item_type; product_variant_id FK nullable; raw_material_id FK "
     "nullable; quantity_on_hand; quantity_reserved; average_cost; updated_at",
     "Exactly one item FK set; unique warehouse+item; quantities >= 0 by policy."],
    ["stock_movements", "id PK; movement_number UQ; movement_type; warehouse_id FK; source_type; source_id; load_id "
     "FK nullable; movement_date; status; posted_by FK; posted_at",
     "Source-linked; posted movement immutable. Route types load_issue, load_return, route_sale, damage, and "
     "shortage reference load_id."],
    ["stock_movement_lines", "id PK; movement_id FK; product_variant_id FK nullable; raw_material_id FK nullable; "
     "qty_in; qty_out; unit_cost; total_cost", "Exactly one item FK; one direction per line; qty > 0."],
    ["stock reservations", "id PK; warehouse_id FK; item_type; item_id; source_type; source_id; quantity; status; "
     "expires_at", "Optional explicit reservation ledger; do not conflate reserved with physical stock."],
], CAT)

d.h2("4.7 Customers, Sales, Invoices, Returns and Payments")
d.table(HDR, [
    ["customers", "id PK; customer_code UQ; name; customer_type; phone; email; credit_limit; payment_terms; "
     "assigned_salesman_id FK nullable; opening_balance; active", "Opening balance must be journal-backed."],
    ["customer_addresses", "id PK; customer_id FK; label; address; area; city; is_default",
     "One default address per customer where required."],
    ["sales_orders", "id PK; order_number UQ; customer_id FK; salesman_id FK nullable; sales_channel; order_date; "
     "delivery_address_id FK; subtotal; discount; tax; total; status",
     "Channel = direct or salesman; salesman optional for direct."],
    ["sales_order_items", "id PK; order_id FK; product_variant_id FK; quantity; unit_price; discount; tax; line_total",
     "Preserve requested quantity and fulfilled quantity via delivery records."],
    ["sales_invoices", "id PK; invoice_number UQ; order_id FK nullable; customer_id FK; salesman_id FK nullable; "
     "load_id FK nullable; invoice_date; due_date; subtotal; discount; tax; total; status; journal_entry_id FK "
     "nullable",
     "Invoice may be direct, order-linked, or a route spot sale (load_id set); posting creates receivable/revenue."],
    ["sales_invoice_items", "id PK; invoice_id FK; product_variant_id FK; description_snapshot; quantity; unit_price; "
     "cost_price_snapshot; discount; tax; line_total", "Cost snapshot supports historical gross profit."],
    ["sales_returns", "id PK; return_number UQ; invoice_id FK; customer_id FK; return_date; reason; refund_amount; "
     "status; journal_entry_id FK nullable", "Return must reference original invoice."],
    ["sales_return_items", "id PK; return_id FK; invoice_item_id FK; quantity; condition; restock; "
     "restock_warehouse_id FK", "Cannot return more than eligible invoiced quantity."],
    ["payments", "id PK; payment_number UQ; party_type; customer_id FK nullable; supplier_id FK nullable; "
     "payment_date; amount; method; cash_bank_account_id FK; collection_channel; collected_by_employee_id FK "
     "nullable; load_id FK nullable; reference; status; journal_entry_id FK nullable",
     "Exactly one party FK; amount > 0; payment receipt/payment direction explicit. Route collections require "
     "collected_by_employee_id and load_id and post to Salesman Cash in Hand."],
    ["payment_allocations", "id PK; payment_id FK; target_type; target_id; amount",
     "Recommended robust document-allocation design; validate target belongs to same party and allocated sum <= "
     "payment amount."],
], CAT)

d.h2("4.8 Delivery, Vehicles and Containers")
d.table(HDR, [
    ["vehicles", "id PK; registration_number UQ; ownership_type; vehicle_type; owner_employee_id FK nullable; "
     "capacity_value; capacity_unit_id FK; active", "ownership_type = company or personal."],
    ["vehicle_assignments", "id PK; vehicle_id FK; employee_id FK; assigned_from; assigned_to; assignment_type",
     "No overlapping active assignments unless explicitly allowed."],
    ["deliveries", "id PK; delivery_number UQ; sales_order_id FK nullable; sales_invoice_id FK nullable; customer_id "
     "FK; load_id FK nullable; vehicle_id FK; driver_employee_id FK; salesman_id FK nullable; delivery_date; "
     "dispatched_at; completed_at; status; delivery_charge; received_by_name; delivered_at; pod_signature_file; "
     "pod_photo_file; pod_notes",
     "Can be multiple deliveries per order. sales_order_id or sales_invoice_id required (spot sales have no order). "
     "Route drops reference load_id. received_by_name to pod_notes hold proof of delivery."],
    ["delivery_items", "id PK; delivery_id FK; product_variant_id FK; sales_order_item_id FK nullable; "
     "sales_invoice_item_id FK nullable; dispatched_qty; delivered_qty; returned_qty; undelivered_qty; "
     "return_reason",
     "CHECK dispatched = delivered + returned + undelivered. On a route, returned and undelivered quantities stay in "
     "vehicle stock."],
    ["container_types", "id PK; code UQ; name; capacity_value; capacity_unit_id FK; deposit_amount; active",
     "Deposit amount is configurable."],
    ["returnable_containers", "id PK; serial_number UQ; container_type_id FK; status; current_warehouse_id FK "
     "nullable; current_customer_id FK nullable", "Optional per-container serialization."],
    ["container_transactions", "id PK; transaction_number UQ; customer_id FK; container_type_id FK; "
     "transaction_type; quantity; deposit_amount; source_type; source_id; delivery_id FK nullable; load_id FK "
     "nullable; handled_by_employee_id FK nullable; transaction_date; status",
     "Issue/return/damage/loss/deposit/refund/adjustment; separate container ledger. Route bottle exchange "
     "references the delivery, load, and salesman."],
], CAT)

d.h2("4.9 Commission and Payroll")
d.table(HDR, [
    ["commission_plans", "id PK; name; calculation_basis; period_type; effective_from; effective_to; active",
     "Basis examples: invoice, collection, delivered quantity, product quantity, gross profit."],
    ["commission_rules", "id PK; plan_id FK; product_variant_id FK nullable; min_basis; max_basis; commission_type; "
     "rate; fixed_amount; priority; active", "Validate rule overlaps and priority; support tiered rules."],
    ["salesman_commission_assignments", "id PK; employee_id FK; plan_id FK; effective_from; effective_to",
     "Effective-dated assignment."],
    ["commission_calculations", "id PK; employee_id FK; plan_id FK; payroll_period_id FK; eligible_basis_total; "
     "commission_amount; status; calculated_at; approved_by FK", "Calculation header."],
    ["commission_calculation_lines", "id PK; calculation_id FK; source_type; source_id; rule_id FK; basis_amount; "
     "quantity; rate_snapshot; amount; adjustment_amount", "Auditable source/rule snapshot; supports reversals."],
    ["payroll_periods", "id PK; name; start_date; end_date; payment_date; status", "UQ(start_date, end_date)."],
    ["payrolls", "id PK; payroll_number UQ; employee_id FK; period_id FK; basic; allowances; commission; bonus; "
     "overtime; deductions; net_pay; status; approved_by FK; paid_at",
     "UQ(employee_id, period_id); prevent duplicate payroll."],
    ["payroll_items", "id PK; payroll_id FK; salary_component_id FK nullable; description; item_type; amount",
     "Detailed earning/deduction breakdown, including salesman shortage recoveries."],
], CAT)

d.h2("4.10 Accounting, Expenses and Audit")
d.table(HDR, [
    ["accounts", "id PK; account_code UQ; name; account_type; parent_id FK nullable; normal_balance; "
     "is_control_account; active", "Account types: asset, liability, equity, revenue, expense."],
    ["accounting_periods", "id PK; name; start_date; end_date; status; closed_by FK; closed_at",
     "No posting to closed periods without controlled reopen."],
    ["journal_entries", "id PK; entry_number UQ; entry_date; description; source_type; source_id; period_id FK; "
     "status; posted_by FK; posted_at; reversal_of_id FK nullable",
     "Posted entries immutable; reversal links original."],
    ["journal_entry_lines", "id PK; journal_entry_id FK; account_id FK; description; debit; credit; customer_id FK "
     "nullable; supplier_id FK nullable; employee_id FK nullable",
     "Each line has debit XOR credit; posted journal total debit = total credit."],
    ["expense_categories", "id PK; name; expense_account_id FK; description; active",
     "Category maps expense to chart of accounts."],
    ["expenses", "id PK; expense_number UQ; category_id FK; expense_date; description; amount; payment_status; "
     "payment_account_id FK nullable; paid_by_employee_id FK nullable; load_id FK nullable; receipt_file; status; "
     "journal_entry_id FK nullable",
     "Unpaid expense creates payable; paid expense credits cash/bank. Route expenses paid from collected cash "
     "reference load_id and credit Salesman Cash in Hand."],
    ["cash_bank_transactions", "id PK; account_id FK; transaction_date; direction; amount; source_type; source_id; "
     "journal_entry_id FK; reconciliation_status",
     "Reconciliation view/ledger; journal remains financial source of truth."],
    ["audit_logs", "id PK; user_id FK nullable; action; model_name; object_id; old_values JSONB; new_values JSONB; "
     "ip_address; created_at", "Append-only; restrict access."],
    ["notifications", "id PK; user_id FK; title; message; notification_type; read_at; created_at",
     "User-scoped notifications."],
], CAT)

d.h2("4.11 Salesman Load, Route Sales and Settlement")
d.p("These tables record, for every load: how much stock was given to the salesman, which customer received how "
    "much (through deliveries and invoices linked to the load), what came back, which empty bottles were collected, "
    "how much cash was handed over, and any shortage charged to the salesman.")
d.table(HDR, [
    ["salesman_loads", "id PK; load_number UQ; load_date; salesman_id FK; driver_employee_id FK nullable; vehicle_id "
     "FK; source_warehouse_id FK; vehicle_warehouse_id FK; route_area; issued_by FK; accepted_at; dispatched_at; "
     "returned_at; status; remarks",
     "status = draft, issued, on_route, returned, settled, or cancelled. vehicle_warehouse_id must be a vehicle-type "
     "warehouse. One open load per salesman and per vehicle warehouse."],
    ["salesman_load_items", "id PK; load_id FK; product_variant_id FK; loaded_qty; sold_qty; returned_qty; "
     "damaged_qty; short_qty; unit_cost_snapshot",
     "UQ(load_id, product_variant_id). CHECK loaded = sold + returned + damaged + short; all >= 0. loaded_qty "
     "includes top-ups; sold_qty is derived from posted drops."],
    ["salesman_load_containers", "id PK; load_id FK; container_type_id FK; issued_qty; collected_qty; returned_qty; "
     "damaged_qty; short_qty",
     "UQ(load_id, container_type_id). CHECK collected = returned + damaged + short; all >= 0. issued_qty and "
     "collected_qty are derived from container transactions."],
    ["salesman_settlements", "id PK; settlement_number UQ; load_id FK UQ; settlement_date; cash_collected; "
     "deposits_collected; route_expenses; refunds_paid; expected_cash; cash_handed_over; cash_difference; "
     "non_cash_collected; stock_checked_by FK; cash_received_by FK; approved_by FK; approved_at; status; "
     "journal_entry_id FK nullable",
     "One settlement per load. expected_cash = cash_collected + deposits_collected - route_expenses - refunds_paid; "
     "cash_difference = cash_handed_over - expected_cash. Approval locks the load."],
    ["employee_shortages", "id PK; shortage_number UQ; employee_id FK; load_id FK; settlement_id FK; shortage_type; "
     "product_variant_id FK nullable; container_type_id FK nullable; quantity; amount; recovered_amount; status; "
     "approved_by FK; payroll_item_id FK nullable; journal_entry_id FK nullable",
     "shortage_type = stock, container, or cash. recovered_amount <= amount. Waiver or write-off requires approval; "
     "recovery through payroll deduction."],
], CAT)

# ---------------------------------------------------------------- 5
d.h1("5. Critical Relationships and Cardinality")
d.table(["Parent → Child", "Cardinality", "Meaning"], [
    ["Product → ProductVariant", "1 : many", "A product family may have many sizes/packaging variants."],
    ["ProductVariant → ProductPrice", "1 : many", "A variant has effective-dated price records."],
    ["Purchase → PurchaseItem", "1 : many", "Purchase order has one or more lines."],
    ["Purchase → PurchaseReceipt", "1 : many", "One purchase can be received in multiple partial deliveries."],
    ["PurchaseReceipt → ReceiptItem", "1 : many", "Each receipt has line-level accepted/rejected quantities."],
    ["Recipe → RecipeItem", "1 : many", "A recipe consists of raw-material ingredients."],
    ["ProductionBatch → Consumption", "1 : many", "A batch records actual material consumption."],
    ["Warehouse → StockBalance", "1 : many", "Stock is maintained per warehouse and item."],
    ["StockMovement → MovementLine", "1 : many", "A movement contains one or more item movements."],
    ["Customer → SalesOrder", "1 : many", "Customer places multiple orders."],
    ["SalesOrder → Delivery", "1 : many", "An order may be fulfilled in multiple trips."],
    ["SalesInvoice → PaymentAllocation", "1 : many", "An invoice can be settled by multiple partial allocations."],
    ["Payment → PaymentAllocation", "1 : many", "A payment can settle multiple documents."],
    ["Delivery → DeliveryItem", "1 : many", "A delivery contains one or more order lines."],
    ["JournalEntry → JournalEntryLine", "1 : many", "A journal entry must contain balanced debit/credit lines."],
    ["Vehicle → Warehouse (vehicle type)", "1 : 0..1", "Each route vehicle has its own stock location."],
    ["Employee (salesman) → SalesmanLoad", "1 : many", "A salesman takes one load per trip or day."],
    ["SalesmanLoad → SalesmanLoadItem", "1 : many", "Loaded, sold, returned, damaged, and short per variant."],
    ["SalesmanLoad → Delivery", "1 : many", "Each customer drop on the route."],
    ["SalesmanLoad → Payment", "1 : many", "Cash sales and collections taken on the route."],
    ["SalesmanLoad → SalesmanSettlement", "1 : 0..1", "End-of-day settlement of stock, empties, and cash."],
    ["SalesmanSettlement → EmployeeShortage", "1 : many",
     "Stock, container, or cash differences charged to the salesman."],
], [0.32, 0.14, 0.54])

# ---------------------------------------------------------------- 6
d.h1("6. Important Constraints and Indexes")
d.bullets([
    "Unique: users.username; role.code; employee_code; SKU; product_code; supplier_code; customer_code; "
    "warehouse.code; purchase/order/invoice/receipt/delivery/payment/journal numbers; load, settlement, and shortage "
    "numbers.",
    "StockBalance uniqueness: one row per warehouse + product variant OR warehouse + raw material. Implement partial "
    "unique indexes for each item type, or use a normalized inventory_item table.",
    "StockBalance item check: exactly one of product_variant_id and raw_material_id is non-null.",
    "StockMovementLine check: exactly one item FK is populated; quantity is positive; exactly one of qty_in and "
    "qty_out is positive.",
    "DeliveryItem check: dispatched_qty = delivered_qty + returned_qty + undelivered_qty; all values >= 0.",
    "PurchaseReceiptItem check: received_qty = accepted_qty + rejected_qty; all values >= 0.",
    "JournalEntryLine check: debit >= 0, credit >= 0, and exactly one side is positive.",
    "Journal posting service must verify sum(debit) = sum(credit) before changing status to POSTED.",
    "Commission and price effective-date ranges must not overlap for the same plan/product/customer scope unless "
    "explicit priority resolves overlap.",
    "Warehouse check: warehouse_type = vehicle requires vehicle_id; UQ(vehicle_id).",
    "SalesmanLoadItem check: loaded_qty = sold_qty + returned_qty + damaged_qty + short_qty; all values >= 0.",
    "SalesmanLoadContainer check: collected_qty = returned_qty + damaged_qty + short_qty; all values >= 0.",
    "Open-load rule: partial unique indexes on salesman_loads(salesman_id) and salesman_loads(vehicle_warehouse_id) "
    "where status is issued, on_route, or returned.",
    "Delivery check: sales_order_id or sales_invoice_id is not null; customer_id is required.",
    "Payment check: collection_channel = route requires collected_by_employee_id and load_id.",
    "EmployeeShortage check: 0 <= recovered_amount <= amount.",
    "Load issue and load return post paired movements: out of one location and into the other, linked to the same "
    "load.",
    "Index foreign keys, document dates, status, customer/supplier, SKU/barcode, salesman/load, and common report "
    "dimensions.",
])

# ---------------------------------------------------------------- 7
d.h1("7. Recommended Accounting Posting Map")
d.p("The exact account mapping and tax treatment must be approved by the business accountant. The following is a "
    "conceptual posting guide, not tax advice. Route rows assume a Salesman Cash in Hand account (cash held by the "
    "salesman until handover) and an Employee Receivable – Shortages account.")
d.table(["Business event", "Debit", "Credit"], [
    ["Cash sale", "Cash/Bank; Cost of Goods Sold", "Sales Revenue; Finished Goods Inventory"],
    ["Credit sale", "Accounts Receivable; Cost of Goods Sold", "Sales Revenue; Finished Goods Inventory"],
    ["Customer collection", "Cash/Bank", "Accounts Receivable"],
    ["Raw material purchase on credit", "Raw Material Inventory; recoverable tax where applicable",
     "Accounts Payable"],
    ["Supplier payment", "Accounts Payable", "Cash/Bank"],
    ["Production consumption", "Work in Process / Production Cost", "Raw Material Inventory"],
    ["Accepted production output", "Finished Goods Inventory", "Work in Process / Production Cost"],
    ["Paid operating expense", "Expense Account", "Cash/Bank"],
    ["Unpaid operating expense", "Expense Account", "Accounts Payable"],
    ["Refundable customer bottle deposit", "Cash/Bank", "Customer Deposit Liability"],
    ["Deposit refund", "Customer Deposit Liability", "Cash/Bank"],
    ["Payroll accrual", "Salary / Commission Expense", "Payroll Payable"],
    ["Payroll payment", "Payroll Payable", "Cash/Bank"],
    ["Load issue to vehicle", "Finished Goods – Vehicle Stock (optional sub-account)",
     "Finished Goods – Main Warehouse"],
    ["Route cash sale", "Salesman Cash in Hand; Cost of Goods Sold", "Sales Revenue; Finished Goods Inventory"],
    ["Route collection of earlier balance", "Salesman Cash in Hand", "Accounts Receivable"],
    ["Route bottle deposit received", "Salesman Cash in Hand", "Customer Deposit Liability"],
    ["Route expense paid from collected cash", "Expense Account", "Salesman Cash in Hand"],
    ["Cash handed over by salesman", "Cash/Bank", "Salesman Cash in Hand"],
    ["Salesman cash shortage", "Employee Receivable – Shortages", "Salesman Cash in Hand"],
    ["Salesman stock shortage", "Employee Receivable – Shortages (or Inventory Loss per policy)",
     "Finished Goods Inventory"],
    ["Damaged stock write-off", "Inventory Loss / Damaged Stock Expense", "Finished Goods Inventory"],
    ["Shortage recovered through payroll", "Payroll Payable", "Employee Receivable – Shortages"],
    ["Shortage waived", "Shortage / Loss Expense", "Employee Receivable – Shortages"],
], [0.3, 0.35, 0.35])
d.note("If one Finished Goods Inventory account is used for all locations, a load issue or load return creates a stock "
       "movement only and no journal entry.")

# ---------------------------------------------------------------- 8
d.h1("8. Inventory Costing and Stock Posting")
d.bullets([
    "Proposed baseline: perpetual weighted-average cost for raw materials and finished goods, pending accountant "
    "approval.",
    "Purchase receipt increases accepted stock and recalculates weighted average cost.",
    "Production issue consumes raw materials at their current weighted-average cost; production output receives "
    "accumulated batch cost divided by accepted output quantity, subject to overhead allocation policy.",
    "Sales dispatch reduces finished-goods inventory at the recorded cost; invoice item stores a cost snapshot for "
    "historical gross margin.",
    "Returns should restore inventory at the original cost basis where policy and condition permit; "
    "damaged/non-saleable returns require a separate disposition.",
    "Load issue and load return are transfers between locations at the current weighted-average cost; they do not "
    "change total inventory value.",
    "Route sales reduce stock from the vehicle stock location; the invoice stores a cost snapshot as for other sales.",
    "Stock shortages are removed from inventory at cost; the amount charged to the salesman follows the approved "
    "shortage policy.",
    "All inventory posting must run in transaction.atomic with select_for_update on affected stock balance rows.",
])

# ---------------------------------------------------------------- 9-10
d.h1("9. Payment Allocation Design — Important Implementation Note")
d.p("A simple nullable invoice_id / purchase_id design on one allocation table can become ambiguous. Recommended "
    "robust design is Payment + PaymentAllocation(target_type, target_id, amount), with a posting service that "
    "validates target type, party ownership, currency, open balance, and allocation sum. If strict database "
    "referential integrity to both customer invoices and supplier bills is preferred, implement separate "
    "CustomerPaymentAllocation and SupplierPaymentAllocation tables instead of a generic target reference.")

d.h1("10. Polymorphic References — Guardrails")
d.p("Fields such as source_type + source_id are useful for a stock movement, journal entry, container transaction, "
    "or commission source, but a generic integer reference does not create a database-enforced foreign key. Use "
    "Django ContentType only with strict validation and audit controls, or prefer explicit nullable foreign keys / "
    "dedicated source-link tables for critical financial records. Never rely on unvalidated free-text source names. "
    "Route records therefore use an explicit load_id foreign key.")

# ---------------------------------------------------------------- 11
d.h1("11. Suggested Django Application Structure")
d.bullets([
    "config/ — settings, urls, ASGI/WSGI, environment configuration.",
    "apps/accounts/ — custom user, roles, authentication and authorization.",
    "apps/catalog/ — products, variants, units, prices and conversions.",
    "apps/materials/ and apps/suppliers/ — raw materials and suppliers.",
    "apps/purchases/ — purchase orders, receipts and supplier documents.",
    "apps/production/ — recipes, batches, consumption and quality checks.",
    "apps/inventory/ — warehouses, stock balances, movement ledger and reservations.",
    "apps/customers/ and apps/sales/ — customers, orders, invoices and returns.",
    "apps/payments/ — receipts, payments and allocations.",
    "apps/delivery/ and apps/containers/ — fleet, dispatch and returnable container ledger.",
    "apps/route_sales/ — salesman loads, route drops, settlements and shortages.",
    "apps/employees/, apps/commission/, apps/payroll/ — HR, incentives and compensation.",
    "apps/accounting/ and apps/expenses/ — chart of accounts, journals, periods and expenses.",
    "apps/reports/, apps/audit/, apps/notifications/ — reporting and cross-cutting concerns.",
])

# ---------------------------------------------------------------- 12
d.h1("12. Transaction Posting Service Contracts")
d.table(["Service", "Expected atomic responsibilities"], [
    ["post_purchase_receipt(receipt_id)", "Lock receipt; validate accepted/rejected quantities; create stock movement; "
     "update stock balance/cost; create accounting entries if invoice recognition is part of receipt policy; mark "
     "posted."],
    ["complete_production_batch(batch_id)", "Lock batch and stock balances; validate recipe/version and material "
     "availability; post actual consumption; calculate batch cost; add accepted output; record rejected output and "
     "quality disposition."],
    ["post_sales_invoice(invoice_id)", "Validate customer, prices, credit rules and stock policy; create "
     "receivable/revenue and COGS/inventory journals according to dispatch policy; freeze snapshots."],
    ["post_delivery(delivery_id)", "Validate dispatch and reconciliation; post stock dispatch/return movements; update "
     "container transactions; create eligible commission events."],
    ["allocate_payment(payment_id)", "Lock payment and target documents; validate party and open balance; create "
     "allocation; update receivable/payable status; post cash/bank journal."],
    ["approve_payroll(payroll_id)", "Validate period, employee uniqueness, commission approvals, deductions and "
     "totals; freeze payroll values; create payroll payable journal."],
    ["post_journal(entry_id)", "Lock entry; validate open period, account status, debit-credit equality and source "
     "uniqueness; post immutable journal."],
    ["issue_salesman_load(load_id)", "Lock load and stock balances of the source and vehicle locations; check the "
     "open-load rule and stock availability; post paired transfer movements; mark issued."],
    ["post_route_delivery(delivery_id)", "Validate open load, customer, credit limit and vehicle stock; create the "
     "invoice for a spot sale; post stock out of the vehicle location; record container exchange, payment, and proof "
     "of delivery."],
    ["settle_salesman_load(load_id)", "Lock load; check all drops are posted; derive sold quantity, empties collected, "
     "and expected cash; validate quantity and container equations; post return, damage, and shortage movements; "
     "record cash handover and difference; create employee shortages and journals; mark settled."],
], [0.3, 0.7])

# ---------------------------------------------------------------- 13-15
d.h1("13. Security, Audit and Backup")
d.bullets([
    "Enforce object-level authorization in querysets and service functions; prevent insecure direct object "
    "references.",
    "Use PostgreSQL constraints and transactions for critical invariants; use row-level locking for concurrent stock "
    "and payment operations.",
    "Store uploaded receipts/documents in protected storage with access control; validate file type and size.",
    "Keep audit logs append-only and restrict access to privileged roles.",
    "Back up PostgreSQL and uploaded media; encrypt backups where possible; document retention, RPO and RTO; run "
    "periodic restore drills.",
    "Use separate development, staging, and production settings; keep credentials and secret keys outside version "
    "control.",
])

d.h1("14. Implementation Sequence and Migration Notes")
d.bullets([
    "Create the custom User model and AUTH_USER_MODEL before the first migration; changing it later is costly.",
    "Create master-data and reference tables before transactional tables.",
    "Create ledger structures before implementing posting workflows.",
    "Implement inventory and accounting posting through services with atomic transactions and idempotency "
    "keys/source uniqueness.",
    "Seed units, roles, chart of accounts, and initial warehouse through controlled data migrations or management "
    "commands.",
    "Use PostgreSQL in integration and concurrency tests; SQLite is not sufficient to validate row-locking behavior.",
    "Never rewrite posted historical rows during schema changes; use migration/backfill and auditable correction "
    "procedures.",
])

d.h1("15. Open Design Decisions")
d.bullets([
    "Container tracking: quantity-only, serialized, or hybrid by container type.",
    "Deposit policy: amount by container type, customer-specific exceptions, refund conditions, and lost/damaged "
    "treatment.",
    "Vehicle policy: reimbursement per trip, mileage, fuel receipt, fixed allowance, or company vehicle expense "
    "account.",
    "Commission event policy: invoice, delivery, collection, or combinations; define reversals for returns and bad "
    "debts.",
    "Tax policy and invoice requirements: accountant to confirm applicable registrations, rates, exemptions, and "
    "reporting.",
    "Manufacturing overhead: labour, electricity, filtration, depreciation, and allocation method.",
    "Costing policy: weighted average is proposed; accountant/owner approval required.",
    "Payment allocation integrity: choose generic validated target reference or separate customer/supplier allocation "
    "tables.",
    "Vehicle stock: whether stock may stay in a vehicle overnight or every load must be fully returned the same day.",
    "Salesman shortage policy: valuation at cost or selling price, payroll recovery limits, and waiver approval.",
    "Route cash: whether salesmen may pay route expenses from collected cash; salesman discount and credit "
    "authority.",
    "Walk-in spot sales: one walk-in customer account or mandatory customer registration.",
])

d.h1("Appendix A — Core Domain Flow")
d.p("Supplier → Purchase Order → Receipt → Raw Material Stock → Production Batch → Finished "
    "Goods Stock → Sales Order → Invoice → Delivery → Customer Collection. For route sales: "
    "Finished Goods Stock → Salesman Load (vehicle stock) → customer drops and spot invoices → load "
    "return and settlement → cash handover. Returnable container transactions and deposits run alongside the "
    "delivery/customer ledger. Commission and payroll consume approved sales/collection/delivery events. Every "
    "financially relevant event creates or references a balanced journal entry.")

d.h1("Appendix B — Design Status")
d.p("This is a logical database schema and ERD baseline, not a generated migration set. Final implementation should "
    "add field types, on-delete policies, check constraints, partial unique indexes, database-level idempotency, and "
    "exact tax/account mappings. Validate the final schema with real sample transactions and accountant-approved "
    "workflows before production deployment.")

if __name__ == "__main__":
    print(d.build())
