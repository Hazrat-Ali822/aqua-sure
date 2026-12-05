# Plain Labels on Daily Forms Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the daily forms plain-English labels and help text, without any model, migration or behaviour change.

**Architecture:** Labels change where each form defines its fields: `Meta.labels` / `Meta.help_texts` on model forms, `label=` / `help_text=` on plain forms, and the f-string labels built in `__init__`. One test module asserts the new labels render on each form's page.

**Tech Stack:** Django 5.2 forms and templates.

**Spec:** `docs/superpowers/specs/2026-12-05-plain-form-labels-design.md`

## Global Constraints

- Change only `label` and `help_text` values. No validation, queryset, field order, URL, permission or model change.
- `python manage.py makemigrations --check --dry-run` reports "No changes detected".
- Labels exactly as in the spec table "Labels (old → new)". Labels already plain stay.
- Simple, professional English. Never weaken a test; an existing assertion of an old label changes its string only.
- Add a "Form labels" section to `docs/plain-wording.md` with the spec table's old → new pairs.
- No commits unless the controller says so.

## Review Focus

1. **Dynamic labels:** the receipt lines (`accepted_<id>`, `rejected_<id>`), quality `remarks`, and payment allocation labels are built in `__init__`; a test must render a real form with data so those labels appear.
2. **Shared mixins:** `PaymentFieldsMixin` / `EmptiesFieldsMixin` serve several forms; changing a shared label changes every form using it — only change what the spec lists.
3. **Model forms rendering `verbose_name`:** list pages and admin keep old names (non-goal) — no test should expect them changed.
4. **Help text that already exists** (for example `paid_from`, `load` on the expense form) is kept.
5. **Error messages** that quote a field label still read naturally after the rename.

---

### Task 1: Buying and production forms

**Files:**
- Modify: `aquasure/apps/purchases/forms.py` (`PurchaseOrderForm`, `PurchaseItemForm`, `ReceiptForm`)
- Modify: `aquasure/apps/production/forms.py` (`BatchForm`, `CompleteBatchForm`)
- Create: `aquasure/apps/core/tests/test_form_labels.py`

- [ ] **Step 1: Write the failing tests** in `test_form_labels.py` (Owner role user; data built through the existing services and `apps.core.tests.factories`):
  - `test_order_to_supplier_form`: GET `purchases:purchase_create` contains "Deliver to godown", "Expected delivery date", "Material", "Price per unit (PKR)".
  - `test_receive_stock_form`: approved order for "Cap 55 mm"; GET `purchases:receipt_create` contains "Godown", "Date received", "Cap 55 mm: good quantity", "Cap 55 mm: rejected quantity", "Not taken into stock; stays on the order."
  - `test_plan_bottles_form`: GET `production:batch_create` contains "Bottles to make" and "Material is taken from this godown, and good bottles go into it."
  - `test_mark_bottles_made_form`: planned batch; GET its complete page contains "Bottles made", "Good bottles (go to stock)", "Bad bottles (kept out of stock)", "All bottles filled, good and bad."
- [ ] **Step 2: Run** `..\.venv\Scripts\python.exe manage.py test apps.core.tests.test_form_labels` — expected: FAIL.
- [ ] **Step 3: Change the labels and help text** per the spec table.
- [ ] **Step 4: Run** the module, then `apps.purchases apps.production` — expected: OK.

### Task 2: Sales, payments, expense and route forms, plus glossary

**Files:**
- Modify: `aquasure/apps/sales/forms.py` (`CounterSaleForm`), `aquasure/apps/payments/forms.py` (`AllocationFieldsMixin`), `aquasure/apps/expenses/forms.py` (`ExpenseForm`), `aquasure/apps/route_sales/forms.py` (`LoadForm`)
- Modify: `docs/plain-wording.md`
- Test: `aquasure/apps/core/tests/test_form_labels.py`

- [ ] **Step 1: Add failing tests:**
  - `test_new_sale_form`: GET `sales:invoice_create` contains "Sell from godown", "Sale date".
  - `test_money_received_allocation`: customer with one open bill; GET the payment form for that customer contains "Put towards bill " + the invoice number.
  - `test_new_expense_form`: GET `expenses:expense_create` contains "Type of expense", "What it was for", "Paid to", "How it was paid", "Paid from (cash or bank)", "Salesman load", "Bill or receipt number", and still "Only for expenses paid now."
  - `test_salesman_load_form`: GET the load create page contains "Vehicle", "From godown", "Area", "Notes".
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Change the labels** per the spec table; add the glossary section.
- [ ] **Step 4: Run** the module, the touched apps, then the full suite, `ruff check .`, `ruff format --check .`, `makemigrations --check --dry-run` — expected: all pass, "No changes detected".
