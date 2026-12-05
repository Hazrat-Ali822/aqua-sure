# Profit and Production Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show what can be made from stock, record why fewer bottles were made, and give the owner one monthly Profit and production page.

**Architecture:** Read-only capacity in `apps/production/capacity.py`; two additive fields on `ProductionBatch` saved by `complete_batch()`; a new `reports:profit_production` view built on `apps.accounting.reports.profit_and_loss()` plus batch and invoice aggregates; template and message wording changes.

**Tech Stack:** Django 5.2, server-rendered templates, SQLite now / PostgreSQL later.

**Spec:** `docs/superpowers/specs/2026-12-06-profit-and-production-design.md` (binding; read the whole spec before each task).

## Global Constraints

- One migration only: `ProductionBatch.shortfall_reason` (choices, blank) and `shortfall_note` (max 255, blank). After Task 2, `makemigrations --check` must be clean.
- No change to posting rules, costing, journals, or existing permissions. Batches stay immutable after completion.
- Warnings never block a real entry: they require a confirmation tick box, then save.
- Profit figures come only from `profit_and_loss(start, end)`; the page must equal the accountant's Profit and loss report for the same month.
- New money figures need `accounting.view_financial_reports`; batch rows also need `reports.view_production_report`.
- Decimal only; money shown as `PKR 1,234.50`.
- Strict CSP, 375 px, headings in order, warnings carry text, fixed query counts (add new pages to `apps/core/tests/test_query_counts.py`).
- Plain simple English, words from `docs/plain-wording.md`; add new words there.
- No commits unless the controller says so.

## Review Focus

1. **Capacity edge cases:** zero or negative free material, a recipe material with no stock row, no recipe in effect, planned batches in another godown (must not reduce this godown).
2. **Shortfall rule:** reason required only when made < planned; "Other" requires a note; re-submitting the same completion key must not change the saved reason.
3. **Month boundaries:** first and last day of the month, a month with no data (all zeros, no errors), the picker never offers a future month.
4. **Reconciling line:** Section 3 totals must equal Section 1 sales and cost of sales, including when route sales or manual journals exist.
5. **Permission split:** a user with production report but not financial reports sees no money; with financial reports but not production report sees money but no batch rows.

---

### Task 1: "What you can make now" on the plan form

**Files:** Create `aquasure/apps/production/capacity.py`, `aquasure/apps/production/tests/test_capacity.py`. Modify `aquasure/apps/production/forms.py` (`BatchForm`: `plan_anyway` BooleanField, required False), `aquasure/apps/production/views.py` (`BatchCreateView`), its template.

**Interfaces — produces:**
- `@dataclass(frozen=True) class CapacityLine: variant: ProductVariant; can_make: int | None; limited_by: RawMaterial | None` (`can_make` None = no recipe in effect).
- `production_capacity(warehouse: Warehouse, on_date: date) -> list[CapacityLine]` — spec section 1 formula with free = on hand − planned material of *Planned* batches in that godown; sorted by product name; fixed query count.

- [ ] Tests first: no stock → 0 limited by the first material; free reduced by a planned batch in the same godown, not by one in another godown; wastage applied; no recipe → `can_make is None`; query count fixed for 1 vs 5 variants; plan form with planned > can make and no tick → 200 with the warning text and no batch saved; with `plan_anyway` → batch saved; page shows the table and "Each line assumes all this material goes to that product."
- [ ] Implement; run `apps.production`, then full suite.

### Task 2: "Why fewer?" and material check

**Files:** Modify `aquasure/apps/production/models.py` (+ one migration), `services.py` (`complete_batch(..., shortfall_reason: str = "", shortfall_note: str = "")`), `forms.py` (`CompleteBatchForm`: `shortfall_reason` ChoiceField with a blank choice, `shortfall_note` CharField max 255, `numbers_confirmed` BooleanField), `views.py` (`CompleteBatchView`, `BatchDetailView` shows reason and note), tests in `apps/production/tests/`.

**Interfaces — produces:** `ProductionBatch.ShortfallReason` TextChoices exactly as the spec lists (values and labels); fields `shortfall_reason`, `shortfall_note`.

- [ ] Tests first: made < planned without reason → form error "Choose why fewer bottles were made."; "Other" without note → "Write a short note for Other."; made ≥ planned → reason ignored and stored blank; reason and note saved and shown on the batch detail; resubmitting the same completion key keeps the first reason; material used 50 % of expected (expected = planned material × made ÷ planned bottles) without tick → warning text from the spec, nothing posted; with `numbers_confirmed` → posted; within 90–120 % → no warning; audit event details include the reason.
- [ ] Implement, `makemigrations` (one migration), run `apps.production`, full suite, `makemigrations --check`.

### Task 3: Profit and production page, sidebar link, dashboard card

**Files:** Create `aquasure/apps/reports/profit.py` (data), view in `aquasure/apps/reports/views.py` or a new `profit_views.py`, template `aquasure/templates/reports/profit_production.html`, tests `aquasure/apps/reports/tests/test_profit_production.py`. Modify `apps/reports/urls.py` (`profit-and-production/`, name `profit_production`), `templates/app/shell.html` (top-level link above Reports, guarded by `perms.accounting.view_financial_reports`), `apps/dashboard/views.py` + `templates/dashboard/home.html` (card **Profit this month** / **Loss this month**), `apps/core/tests/test_query_counts.py`, `docs/plain-wording.md`.

**Interfaces — produces:** `month_summary(start: date, end: date) -> MonthSummary` (sales, cost_of_sales lines, other cost lines, profit — from `profit_and_loss`), `batch_rows(start, end)`, `product_sales(start, end)` with the reconciling line.

- [ ] Tests first: page profit equals `profit_and_loss(start, end)` net and the accountant's report for the same month (build data with sales, a cost-of-sales posting, an approved paid expense); "Loss" shown in text when negative; month picker offers 12 months, no future month, `?month=2026-11` works, bad value falls back to this month; batch rows show reason; Section 3 totals equal Section 1 with a manual journal to revenue present (reconciling line appears); permission split as in Review Focus 5; dashboard card only with the financial permission and equals the page figure; sidebar link text equals the page h1; query count fixed.
- [ ] Implement; run `apps.reports apps.dashboard apps.core`, full suite.

### Task 4: Plain words on detail pages and messages

**Files:** `aquasure/apps/production/views.py`, `aquasure/apps/purchases/views.py` and `templates/purchases/receive.html`, `aquasure/apps/sales/views.py`, any template showing these labels, tests asserting old strings (string-only updates), `docs/plain-wording.md`.

- [ ] Apply every row of the spec table in section 5 (labels, messages, intros, button, breadcrumbs, 2-decimal display of unit price and cost on these pages). Tests first for the new messages and labels; existing assertions change strings only.
- [ ] Run touched apps, full suite, ruff check/format, `makemigrations --check`.
