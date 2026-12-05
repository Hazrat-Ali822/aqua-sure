# Simple Dashboard and Plain Wording Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the technical dashboard with a business dashboard (stock received → bottles made → sales → money) and rename the sidebar, page titles, buttons and report titles in plain English, without changing any business logic.

**Architecture:** Read-only aggregate queries live in a new `apps/dashboard/metrics.py`; the dashboard view calls only the functions the user is permitted to see. A shared `total_receivable()` keeps "Money to collect" equal to the receivables report. Wording changes are confined to view `title`/`add_label`/`heading` attributes, `templates/app/shell.html` and templates.

**Tech Stack:** Python 3.10, Django 5.2, server-rendered templates, existing CSS tokens. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-02-simple-dashboard-design.md`

## Global Constraints

- No new models, migrations, business rules or permission changes. `python manage.py makemigrations --check` must report no changes.
- No change to model `verbose_name`s or form field labels.
- All application text in simple English; no Urdu or Roman Urdu.
- Quantities are never summed across product variants; each variant is its own line with its own unit.
- No user sees a dashboard figure they cannot see today (permission table in the spec, section "Rules").
- Money uses `Decimal`; no `float`.
- CSP stays strict: no inline `<script>` or `style=` attributes.
- Works at 375 px width; headings in order; warnings carry text, not only colour.
- Commands run from `aquasure/` with `..\.venv` active: `python manage.py test`, `ruff check .`, `ruff format --check .`.
- Commits happen only after the user has authorised committing on this branch.

## Review Focus

1. **Empty business (no data yet):** a brand-new install must render the dashboard with zeros or "Nothing yet" text, not errors or blank boxes. → test in Task 3.
2. **Partially permitted user (for example Storekeeper):** sees only the cards their permissions allow, and no money figures. → test in Task 4.
3. **Returns larger than sales in a period:** net sales may be negative; it must display as negative, not crash or clamp. → test in Task 2.
4. **Planned and cancelled batches:** only completed batches count towards "Bottles made"; a planned batch must not produce a shortfall warning. → test in Task 2.
5. **Many rows:** query count on the dashboard must not grow with the number of invoices, batches or materials. → test in Task 4.

---

### Task 1: Shared receivables total

**Files:**
- Create: `aquasure/apps/reports/queries.py`
- Test: `aquasure/apps/reports/tests/test_receivable_total.py`

**Interfaces:**
- Produces: `total_receivable() -> Decimal` in `apps/reports/queries.py`.
  Equals Σ(`SalesInvoice.total - settled_amount` where `total > settled_amount`) − Σ(`CustomerPayment.amount - allocated_amount` where positive) − Σ(`SalesReturn.credit_amount - allocated_amount` where positive). Three aggregate queries; `Coalesce` to `Decimal("0.00")`.

- [ ] **Step 1: Write the failing tests**
  - `test_total_receivable_is_zero_with_no_data`: `assertEqual(total_receivable(), Decimal("0.00"))`.
  - `test_total_receivable_matches_report_summary`: post a counter sale on credit of PKR 1,000 for customer A, a payment of PKR 300 allocated to it, and an unapplied payment of PKR 50 for customer B (use `post_counter_sale` and `record_payment` with the `apps.core.tests.factories` helpers). Assert `total_receivable() == Decimal("650.00")` and that the receivables report response contains `"PKR 650.00"`.
- [ ] **Step 2: Run** `python manage.py test apps.reports.tests.test_receivable_total` — expected: ImportError / FAIL.
- [ ] **Step 3: Implement `total_receivable()`.** `ReceivablesReportView` is not changed; the test proves the two agree.
- [ ] **Step 4: Run the test module and `python manage.py test apps.reports`** — expected: OK.
- [ ] **Step 5: Commit** (if authorised): `git commit -m "Add shared receivables total for the dashboard"`

### Task 2: Dashboard metrics

**Files:**
- Create: `aquasure/apps/dashboard/metrics.py`
- Test: `aquasure/apps/dashboard/tests/test_metrics.py`

**Interfaces:**
- Consumes: `total_receivable()` (Task 1).
- Produces (all read-only, all take inclusive `start: date, end: date` unless noted):
  - `period_ranges(today: date) -> dict[str, tuple[date, date]]` → `{"today": (today, today), "month": (today.replace(day=1), today)}`.
  - `@dataclass(frozen=True) class QuantityLine: name: str; unit: str; quantity: Decimal`
  - `@dataclass(frozen=True) class MadeLine: name: str; unit: str; planned: Decimal; made: Decimal; rejected: Decimal` with property `shortfall -> Decimal` = `max(planned - made, 0)`.
  - `@dataclass(frozen=True) class MaterialUseLine: name: str; unit: str; planned: Decimal; used: Decimal` with property `overused -> bool` = `used > planned`.
  - `stock_received(start, end) -> tuple[int, list[QuantityLine]]` — count of `PurchaseReceipt` by `received_date`; per raw material Σ `PurchaseReceiptItem.accepted_qty` (what entered stock), unit = material unit symbol.
  - `bottles_made(start, end) -> list[MadeLine]` — completed `ProductionBatch` by `production_date`, grouped by `product_variant`; name = `str(variant)`, unit = variant capacity unit symbol.
  - `material_used(start, end) -> list[MaterialUseLine]` — `ProductionConsumption` of completed batches in range, grouped by raw material.
  - `sales(start, end) -> tuple[Decimal, list[QuantityLine]]` — net amount = Σ `SalesInvoiceItem.line_total` by `invoice__invoice_date` − Σ `SalesReturnItem.credit_amount` by `sales_return__return_date`; per-variant net quantity likewise (same rule as `SalesReportView`).
  - `money_received(start, end) -> Decimal` — Σ `CustomerPayment.amount` by `payment_date`.
  - `stock_in_godown() -> list[StockLine]` where `@dataclass(frozen=True) class StockLine: name: str; unit: str; quantity: Decimal; below_minimum: bool` — `StockBalance` in warehouses with `warehouse_type=WarehouseType.MAIN`, summed per item; minimum from `RawMaterial.minimum_stock` / the variant's minimum stock field.
  - `needs_attention(user) -> list[tuple[str, int, str]]` — `(label, count, url_name)` for non-zero counts the user may view: `("Orders to suppliers waiting for approval", draft PurchaseOrder count, "purchases:purchase_list")`, `("Expenses waiting for approval", draft Expense count, "expenses:expense_list")`, `("Salesman shortages not cleared", open EmployeeShortage count, "route_sales:shortage_list")`, `("Batches that used more material than planned", count of this month's completed batches with any consumption actual > planned, "production:batch_list")`.
  - Each function issues a fixed number of queries (aggregate `.values().annotate()`), lines sorted by name.

- [ ] **Step 1: Write the failing tests** (`test_metrics.py`, data built through the existing posting services so it is realistic):
  - `test_period_ranges`: for `date(2026, 12, 5)` → today `(12-05, 12-05)`, month `(12-01, 12-05)`.
  - `test_everything_empty`: each function returns `0` / `Decimal("0")` / `[]`.
  - `test_stock_received_counts_accepted_quantity_per_material`: one receipt of 1,000 caps accepted 990 → `(1, [QuantityLine("Cap 55 mm", "pc", Decimal("990"))])`.
  - `test_bottles_made_only_counts_completed_batches`: one completed batch planned 100 made 95 rejected 3, one planned batch planned 50 → one `MadeLine` with `planned=100, made=95, rejected=3, shortfall=5`.
  - `test_material_used_flags_overuse`: completed batch with cap planned 100 used 104 → `overused is True`.
  - `test_sales_nets_returns_and_can_be_negative`: invoice PKR 500 last month, return PKR 200 this month, no sales this month → `sales(month)` amount `Decimal("-200.00")`.
  - `test_sales_keeps_variants_separate`: two variants sold 10 and 3 → two `QuantityLine`s, quantities 10 and 3 (no total).
  - `test_stock_in_godown_ignores_vehicle_stock_and_flags_minimum`: main stock 20 with minimum 50 → `below_minimum is True`; stock in a vehicle location not included.
  - `test_needs_attention_hides_zero_and_unpermitted`: one draft purchase order; user without `purchases.view_purchaseorder` → `[]`; with it → one entry with count 1.
- [ ] **Step 2: Run** `python manage.py test apps.dashboard.tests.test_metrics` — expected: FAIL (module missing).
- [ ] **Step 3: Implement `apps/dashboard/metrics.py`** to the interfaces above.
- [ ] **Step 4: Run the module** — expected: OK.
- [ ] **Step 5: Commit** (if authorised): `git commit -m "Add read-only dashboard metrics"`

### Task 3: Dashboard view and template

**Files:**
- Modify: `aquasure/apps/dashboard/views.py`, `aquasure/templates/dashboard/home.html`
- Modify: `aquasure/static/css/` (the stylesheet that holds `.tile-grid`; add card/list styles there)
- Modify: `aquasure/apps/dashboard/tests/test_dashboard.py`

**Interfaces:**
- Consumes: everything in Task 2.
- Produces context keys: `quick_actions: list[tuple[str, str]]` (label, url), `periods: list[dict]` (one per `"Today"`/`"This month"` holding only permitted figures), `money_to_collect: Decimal | None`, `stock: list[StockLine] | None`, `attention: list`, `has_anything: bool`.

Permission per figure (copied from the spec):

| Figure | Permission |
| --- | --- |
| Stock received | `purchases.view_purchasereceipt` |
| Bottles made, material used | `reports.view_production_report` |
| Sales | `reports.view_sales_report` |
| Money received | `payments.view_customerpayment` and `reports.view_sales_report` |
| Money to collect | `reports.view_receivables_report` |
| Stock in godown | `inventory.view_stockbalance` |

Quick actions (label → url name → permission): "Stock received" → `purchases:purchase_list` → `purchases.add_purchasereceipt` (receiving starts from an order); "Bottles made" → `production:batch_create` → `production.add_productionbatch`; "New sale" → `sales:invoice_create` → `sales.add_salesinvoice`; "Money received" → `payments:payment_create` → `payments.add_customerpayment`; "New expense" → `expenses:expense_create` → `expenses.add_expense`. Verify each codename exists in `apps/accounts/roles.py` before use; if one differs, use the permission that currently guards that view.

- [ ] **Step 1: Update the tests first:**
  - Remove the enquiry-tile and failed-sign-in assertions; add `test_dashboard_has_no_website_or_security_tiles`: Owner response `assertNotContains` "website enquiries", "Failed sign-ins", "Your access".
  - `test_owner_sees_all_sections`: Owner role → contains "Stock received", "Bottles made", "Sales", "Money received", "Money to collect", "Stock in godown", "Today", "This month".
  - `test_empty_install_renders`: Owner, no data → status 200 and contains "Nothing yet".
  - `test_user_without_role_sees_plain_message`: no role → contains "Your account has no work areas yet. Ask the owner to give you access." and no section headings.
  - `test_shortfall_warning_text`: completed batch planned 100 made 95 → contains "5 fewer than planned".
- [ ] **Step 2: Run** `python manage.py test apps.dashboard` — expected: FAIL.
- [ ] **Step 3: Implement** the view (`<h1>` "Home"; sections in spec order: quick actions, the chain, stock in godown, needs attention) and template; cards link to the matching list or report. Money shown as `PKR {value:,.2f}` like the reports. Overuse text: "used more than planned".
- [ ] **Step 4: Run** `python manage.py test apps.dashboard` — expected: OK.
- [ ] **Step 5: Commit** (if authorised): `git commit -m "Show the business chain on the dashboard"`

### Task 4: Dashboard access and query-count tests

**Files:**
- Modify: `aquasure/apps/dashboard/tests/test_dashboard.py`, `aquasure/apps/core/tests/test_query_counts.py`

- [ ] **Step 1: Write the tests:**
  - `test_storekeeper_sees_no_money`: Storekeeper role → `assertNotContains` "PKR", "Money to collect", "Sales".
  - `test_each_figure_follows_its_permission`: for each row of the Task 3 permission table, a user holding only that permission sees that figure's heading and none of the others.
  - In `test_query_counts.py` add `("dashboard:home", {})` to the pages checked as Owner, so the query count with few rows equals the count with many rows.
- [ ] **Step 2: Run** `python manage.py test apps.dashboard apps.core.tests.test_query_counts` — expected: OK; if a count grows, fix the query in `metrics.py`, not the test.
- [ ] **Step 3: Commit** (if authorised): `git commit -m "Test dashboard permissions and query counts"`

### Task 5: Sidebar and glossary

**Files:**
- Modify: `aquasure/templates/app/shell.html`
- Create: `docs/plain-wording.md` (the old → new tables from the spec, sections 2 and 3)
- Test: `aquasure/apps/dashboard/tests/test_navigation.py`

Groups and labels exactly as in the spec table "2. Sidebar". Every existing `{% if perms... %}` check is kept unchanged on its link. A group's `<details>` renders only if at least one link inside it renders. "For accountant" and "Other" have no `open` attribute unless the current page is inside them. "Audit log" moves into "For accountant" as "Activity log"; "Website enquiries" moves into "Other" as "Website messages".

- [ ] **Step 1: Write the tests:**
  - `test_owner_menu_uses_plain_names`: Owner → contains "Stock received", "Bottles made", "Stock in godown", "Money received", "Customer balances", "Bottles with customers", "Salesman loads", "Godowns", "For accountant"; does not contain the link text "Goods receipts", "Master data", "Stock on hand".
  - `test_every_old_link_still_present_for_owner`: for every URL name the old sidebar linked to (list it in the test), `reverse(name)` appears in the Owner response.
  - `test_salesman_menu_has_no_accountant_group`: Salesman → `assertNotContains` "For accountant".
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Rewrite the nav block of `shell.html`** and write `docs/plain-wording.md`.
- [ ] **Step 4: Run** `python manage.py test apps.dashboard` — expected: OK.
- [ ] **Step 5: Commit** (if authorised): `git commit -m "Regroup the sidebar with plain names"`

### Task 6: Page titles, buttons and report titles

**Files (modify the `title`, `add_label` and `heading` values only):**
`apps/purchases/views.py`, `apps/production/views.py`, `apps/inventory/views.py`, `apps/inventory/stock_views.py`, `apps/sales/views.py`, `apps/payments/views.py`, `apps/route_sales/views.py`, `apps/containers/views.py`, `apps/expenses/views.py`, `apps/payroll/views.py`, `apps/accounting/views.py`, `apps/reports/views.py`, `apps/website/` staff enquiry list view, `apps/audit/views.py`, `templates/reports/index.html`, and the matching tests.

Rule: a list page's `title` equals its sidebar label; its `add_label` is "New …" / a plain verb; a create page's heading is "New …". Values (old → new):

| View | title | add_label / heading |
| --- | --- | --- |
| Purchase list | Orders to suppliers | New order to supplier |
| Receipt list | Stock received | heading on receive page: "Receive stock" |
| Batch list | Bottles made | "Plan a production batch" → "Plan bottles to make" |
| Parameter list | Quality checks | New quality check |
| Stock balance list | Stock in godown | Adjust stock (unchanged) |
| Movement list | Stock in and out | — |
| Warehouse list | Godowns | New godown |
| Sales order list | Customer orders | New customer order |
| Invoice list | Sales | "Counter sale" → "New sale" |
| Return list | Returns | — |
| Payment list | Money received | New money received; "Record payment: {name}" → "Money received from {name}" |
| Account list | Customer balances | — |
| Supplier payment list | Payments to suppliers | "Pay supplier" (unchanged) |
| Container holding list | Bottles with customers | — |
| Load list | Salesman loads | — |
| Drop list | Deliveries | "Record drop" → "Record delivery" |
| Shortage list | Salesman shortages | — |
| Payroll period list | Salaries | — |
| Salary structure list | Salary setup | — |
| Advance list | Advances | — |
| Accounting period list | Month closing | — |
| Ledger reconciliation | Ledger check | — |
| Account ledger | Account details | — |
| Audit event list | Activity log | — |
| Enquiry list | Website messages | — |
| Reports | as in the spec's "Report titles" table | — |

Titles not in this table stay as they are.

- [ ] **Step 1: Find the tests that assert old titles:** `grep -rn` each old title across `apps/*/tests`; list them.
- [ ] **Step 2: Update those assertions to the new wording** (same assertion, new string) and add `test_menu_label_matches_page_title` in `test_navigation.py`: for each sidebar link visible to the Owner, GET the URL and assert the link text appears in the page `<h1>`.
- [ ] **Step 3: Run** `python manage.py test` — expected: FAIL only on the updated assertions.
- [ ] **Step 4: Change the view attributes and report titles.**
- [ ] **Step 5: Run** `python manage.py test` — expected: OK.
- [ ] **Step 6: Commit** (if authorised): `git commit -m "Use plain names for page titles and buttons"`

### Task 7: Final verification

- [ ] **Step 1:** `python manage.py test` — all pass (PostgreSQL-only tests skipped on SQLite, as before).
- [ ] **Step 2:** `ruff check .` and `ruff format --check .` — clean.
- [ ] **Step 3:** `python manage.py makemigrations --check --dry-run` — "No changes detected".
- [ ] **Step 4:** Browser preview with a throwaway database seeded through the services: Owner dashboard at desktop and 375 px, Storekeeper dashboard, sidebar groups, no CSP errors in the console.
- [ ] **Step 5:** Review `git diff main...` for anything outside the files listed in this plan.
- [ ] **Step 6:** Update `task_plan.md` and `progress.md` with the work and the verification results.
