# Profit and Production — Design

Date: 2026-12-06
Follows: `2026-12-02-simple-dashboard-design.md`, `2026-12-05-plain-form-labels-design.md`.

## Intent

The owner (not an accountant) wants one place that answers:

1. **Before making:** with the material in the godown, how many bottles can we make, and which material runs out first?
2. **After making:** how many bottles should have been made, how many were made, and if fewer, why?
3. **For the month:** money from sales, the cost of the bottles sold, all other costs (electricity, salaries, fuel and so on), and the profit or loss.

The data already exists (recipes, stock balances, batches with planned and actual quantities and material cost, invoices with cost of goods, the double-entry ledger). What is missing is the "can make" figure, a reason for a shortfall, and one page that puts it together. The owner tried the workflow in a browser walk-through and found these gaps; they chose "all costs" (not material only) for the profit figure.

## Goals

- A new page **Profit and production** for one calendar month (default: this month), reachable from the sidebar (top-level link just above Reports) and from a new dashboard card **Profit this month**.
- The plan form shows how many bottles each product can be made from current godown stock, and warns before planning more.
- The "Mark bottles made" form asks **why** when fewer bottles were made than planned, and warns when material use does not fit the number of bottles.
- Remaining owner-facing jargon on the production, receipt and sale detail pages and their success messages is replaced with plain words, and money shows 2 decimals.

## Non-goals

- No change to posting rules, costing (weighted average), journals, or permissions of existing screens.
- No per-batch share of overheads (electricity, salaries); overheads are shown only for the month.
- No change to the accountant's Profit and loss report.
- No JavaScript framework; server-rendered only.

## Anti-goals

- A profit figure on the new page that differs from the accountant's Profit and loss report for the same month.
- A user seeing money figures they cannot see today.
- Blocking a real-world entry: warnings ask for confirmation; they never make it impossible to record what actually happened.
- Editing a completed batch (batches stay immutable after completion).

## Approaches

| Approach | Trade-off |
| --- | --- |
| **A. New "Profit and production" page + dashboard card (chosen)** | One clear page; figures come from the same function as the accountant's report, so they always agree. One more page in the menu. |
| B. Everything on the dashboard | No extra page, but the dashboard becomes long and slow to read. |
| C. Simplify the accountant's Profit and loss report | No new page, but it would break the accountant's view (codes, date range). |

## Design

### 1. "Can make" on the plan form (`production:batch_create`)

- Above the form, a small table **What you can make now**, one row per active product variant that has an approved recipe in effect today:
  - **Product**, **Can make** (whole bottles), **Runs out first** (the material that limits it).
  - Can make = the minimum over the recipe's materials of `floor(free ÷ (quantity_required × (1 + wastage_percent/100) ÷ recipe.output_qty))`.
  - **Free** material = `quantity_on_hand` in the godown − the planned material of batches in that godown that are still *Planned* (not yet completed or cancelled). So bottles already planned are not counted twice. *(Builder-check call.)*
  - The table is for the default main godown, with a line under it: "Each line assumes all this material goes to that product."
  - A variant with no recipe in effect is listed with "No recipe yet".
- When the submitted **Bottles to make** is more than Can make for the chosen product **in the chosen godown** (recomputed for that godown), the form is not saved; it shows the warning "Only N bottles can be made with the material in this godown (X runs out first). Tick the box to plan anyway." and a checkbox **Plan anyway**. Ticked → saved as today.
- Computed in a new read-only function `production_capacity(warehouse, on_date) -> list[CapacityLine]` in `apps/production/capacity.py`; fixed number of queries.

### 2. "Why fewer?" and material checks on "Mark bottles made" (`production:batch_complete`)

- New fields on `ProductionBatch` (one migration, additive, nullable/blank):
  - `shortfall_reason`: choices `material_short` "Material ran short", `machine_breakdown` "Machine breakdown", `power_cut` "Power cut", `bad_material` "Bad material", `other` "Other"; blank allowed.
  - `shortfall_note`: text up to 255, blank allowed.
- Form: when **Bottles made** < planned, **Why fewer?** (required) and **Note** (optional, required when "Other") must be filled. When Bottles made ≥ planned, both are ignored and stored blank.
- `complete_batch()` takes `shortfall_reason` and `shortfall_note` keyword arguments (default blank) and saves them in the same transaction; they are part of the completed record and cannot be changed later. The audit event includes them.
- Material check (warning, needs confirmation): for each material, expected = the batch's planned material × bottles made ÷ planned bottles (so the recipe's wastage allowance is included). If used < 90 % of expected or > 120 % of expected, the form shows "Check the numbers: N bottles usually need about E <unit> of <material>, but U was entered." and a checkbox **These numbers are correct**. Ticked → saved.
- The batch detail page shows the reason and note.

### 3. "Profit and production" page

- URL `reports/profit-and-production/` in the `reports` app, name `reports:profit_production`.
- Permission: `accounting.view_financial_reports` (the same as the accountant's Profit and loss report). Batch rows additionally need `reports.view_production_report`; without it that section is hidden.
- Month picker: a `<select>` of the last 12 months plus a "Show" button (GET `?month=YYYY-MM`); default this month; future months not offered.
- **Section 1 — Money this month** (from `apps.accounting.reports.profit_and_loss(start, end)`):
  - **Money from sales** = revenue total.
  - **Cost of bottles sold** = cost of sales total, with one line per account name under it (the ledger's grouping is used as is, so the page always matches the accountant's report; anything booked to a cost-of-sales account shows here by its account name). *(Builder-check call.)*
  - **Other costs** = operating expenses, one line per account using the account name (for example "Electricity", "Salaries", "Fuel"), largest first.
  - **Profit** (or **Loss** in red text when negative) = revenue − cost of sales − operating expenses, exactly the report's net figure.
- **Section 2 — Bottles made this month**, one row per completed batch, newest first:
  - Date, Product, Should make (planned), Made (actual), Good, Bad, **Why fewer?** (reason + note, or "—"), Material cost, Cost per good bottle.
  - Footer: totals of Should make, Made, Good, Bad and Material cost.
- **Section 3 — Bottles sold this month**: per product, quantity sold (net of returns, same rule as the sales report), money from sales, cost of those bottles, and the difference ("Earned on bottles"). Under the product rows, when the totals differ from Section 1, one line **Other sales income and costs (not by product)** shows the difference, so the section's totals equal Section 1's sales and cost of sales. *(Builder-check call.)*
- Each section links to the detailed screen (Profit and loss report, Bottles made list, Sales and profit report) for anyone who wants more.
- All money as `PKR 1,234.50` (2 decimals).

### 4. Dashboard card and sidebar

- Dashboard: a card **Profit this month** (or **Loss this month**) with the net figure and a link to the new page; shown only with `accounting.view_financial_reports`. Uses the same function call as the page.
- Sidebar: top-level link **Profit and production** above Reports, guarded by the same permission. Page `<h1>` equals the link text.

### 5. Plain words on detail pages and messages

| Where | Old | New |
| --- | --- | --- |
| Batch detail | Warehouse / Planned output / Actual output / Accepted / Rejected / Cost per accepted unit / Material cost | Godown / Should make / Made / Good / Bad / Cost per good bottle / Material cost |
| Batch detail materials | Planned / Actual / Unit cost | Should use / Used / Cost each |
| Batch messages | "Batch PB-… planned." / "Batch PB-… completed and posted to stock." | "Plan PB-… saved." / "Bottles saved and added to stock (PB-…)." |
| Receipt | "Post goods receipt" button; "Goods receipt GRN-… posted." | "Save stock received"; "Stock received and added to the godown (GRN-…)." |
| Receive page intro | "Only accepted quantities enter stock; rejected goods stay on order for the supplier to replace." | "Only the good quantity goes into stock. Rejected items stay on the order for the supplier to replace." |
| Plan page intro | "The batch uses the approved recipe…" | "The recipe in use on this date decides how much material each bottle needs." |
| Sale detail | "Invoice SI-… posted."; "Invoice date"; "Goods left from"; "Cost of goods" | "Sale saved (SI-…)."; "Sale date"; "Sold from godown"; "Cost of these bottles" |
| Unit prices and costs on these pages | 4 decimals | 2 decimals for display only (stored values unchanged) |

Breadcrumbs on these pages use the sidebar names (Bottles made, Stock received, Sales).

## Constraints

- Django 5.2, server-rendered templates, strict CSP (no inline script or style), works at 375 px, headings in order, warnings carry text.
- SQLite now (PythonAnywhere); must also work on PostgreSQL.
- One migration only (the two batch fields); `makemigrations --check` clean afterwards.
- Decimal arithmetic only; quantities rounded with the existing helpers.
- Fixed query counts on the new page and the plan form (add them to the query-count test).

## Left to the builder

- Exact layout and CSS of the new page and the capacity table, within existing tokens.
- File split inside `apps/reports` for the new view.
- Exact warning markup, as long as it is accessible (announced with the error summary) and needs the tick box to proceed.
