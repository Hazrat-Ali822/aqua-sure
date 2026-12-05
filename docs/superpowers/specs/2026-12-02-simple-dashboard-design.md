# Simple Dashboard and Plain Wording — Design

Date: 2026-12-02
Branch: `feature/simple-dashboard`

## Intent

AQUA SURE is a medium-sized Pakistani water bottling and supply business. The
people running it are not accountants and many have little formal education.
In a demo, the owner could not follow the ERP: the dashboard showed website
enquiries and failed sign-ins, the sidebar has about 40 links, and the wording
("Goods receipts", "Trial balance", "Receivables", "Master data") is accounting
and software jargon.

What the owner actually wants is a complete record of one chain, and to see
the gaps in it:

1. **Raw material came in** — how much.
2. **Bottles were made** — how many should have been made, how many were made,
   how many were rejected, and how much material was really used.
3. **Bottles were sold** — how many, for how much.
4. **Money came in** — cash received, and money still owed by customers.

The ERP already records all of this. The problem is presentation, not data.

## Goals

- A dashboard that shows the whole chain at a glance, for **Today** and
  **This month**, and lets the user act from it.
- Plain, simple English that an ordinary Pakistani user understands, used
  consistently from the sidebar to the page title and buttons.
- A shorter sidebar, with accountant-only screens grouped out of the way.

## Non-goals

- No new features, models, business rules or workflow changes.
- No change to stock, costing, posting, journal, payroll or permission logic.
- No change to form field labels (the model `verbose_name`s and form labels).
  That is a possible later step, driven by the forms the owner struggles with.
- No Urdu or Roman Urdu text in the application.
- No change to the public website.

## Anti-goals (failure even if it "works")

- Any change that alters a stored figure, a posting or a permission.
- A dashboard figure that disagrees with the existing report for the same
  period (for example "Money to collect" differing from the receivables report).
- Hiding a screen from a user who could reach it before (every screen stays
  reachable; only its place and name change).
- A menu name that differs from the title of the page it opens.

## Approaches considered

| Approach | Summary | Trade-off |
| --- | --- | --- |
| **A. Change the face only** (chosen) | New dashboard, shorter sidebar, plain page titles and buttons | Lowest risk: no business logic changes. Forms keep some technical field names. |
| B. A plus lighter forms | Also hide or pre-fill rarely used form fields | More benefit, but every form must be re-checked. Deferred. |
| C. Shorten the workflows | Merge steps (for example receive stock without a purchase order) | Changes stock and money rules; highest risk to financial integrity. Rejected for now. |

The user chose A, with wording depth "option 2": dashboard, sidebar, and
every page title and button; form field labels unchanged.

## Design

### 1. Dashboard (`apps/dashboard`)

Remove: the "New website enquiries" tile, the "Failed sign-ins" tile and the
"Your access" roles panel.

Add, in this order, each section shown only to users holding the permission
that already guards the underlying screen:

1. **Quick actions** — large buttons to the existing "create" screens:
   Stock received, Bottles made, New sale, Money received, New expense.
   Each button appears only if the user may add that record.
2. **The chain** — four cards side by side (stacked on mobile), each with a
   Today and a This month figure, each linking to the matching list or report:

   | Card | Figures | Source (existing data) |
   | --- | --- | --- |
   | Stock received | Number of receipts; raw material quantity received, per material | `PurchaseReceipt` / receipt items by `received_date` |
   | Bottles made | Per product variant: should have made (planned), made (actual), rejected, and the shortfall with a warning when actual < planned. Below that, per raw material: should have used (planned) and really used (actual), with a warning when actual > planned | Completed `ProductionBatch` by `production_date`; `ProductionConsumption.planned_qty` / `actual_qty` |
   | Sales | Sales total (Rs); quantity sold per product variant | `SalesInvoice` by `invoice_date`, less `SalesReturn` by return date (same rule as the sales report) |
   | Money | Money received (Rs); Money to collect (Rs, all time) | `CustomerPayment` by `payment_date`; receivables as computed by the existing receivables report |

   Quantities are never added across product variants, because variants have
   different sizes and packaging (a carton of 12 and a 19 L bottle are each
   "1" in their own unit). Each variant is shown on its own line with its own
   unit, the same way materials are. No "bottles per carton" conversion is
   invented.
3. **Stock in godown** — current quantity of raw materials and finished
   products in main warehouses, with items below their minimum level flagged.
   Source: `StockBalance`.
4. **Needs attention** — counts with links, only where non-zero: drafts waiting
   for approval (purchase orders, expenses), material used more than planned
   in this month's batches, open salesman shortages.

Rules:

- **Access:** no user may see a figure on the dashboard that they cannot see
  today. Company-wide totals use the permission of the matching report, not
  of the list screen:

  | Figure | Permission required |
  | --- | --- |
  | Stock received | `purchases.view_purchasereceipt` |
  | Bottles made and material used | the production report permission |
  | Sales total and quantity sold | the sales report permission |
  | Money received | `payments.view_customerpayment` and the sales report permission |
  | Money to collect | the receivables report permission |
  | Stock in godown | `inventory.view_stockbalance` |
  | Each "Needs attention" count | the view permission of the list it links to |

  Each figure is checked on its own, server-side, in the view.

- All figures are computed on the server with aggregate queries; the number of
  queries must not grow with the number of rows (add a test like the existing
  query-count regression test).
- Money is shown with the existing money formatting; no float arithmetic.
- "Money to collect" must reuse the receivables calculation (extracted into a
  shared function if needed) so it equals the receivables report total.
- Dates use `timezone.localdate()`; "This month" is the calendar month to date.
- A user with no relevant permission sees a short plain message instead of
  empty sections.

### 2. Sidebar (`templates/app/shell.html`)

Regroup into plain sections. Every existing link stays, with the same
permission check; only the label and group change.

| Group | Links (old name → new name) |
| --- | --- |
| Home | Dashboard → Home |
| Buying | Purchase orders → Orders to suppliers; Goods receipts → Stock received; Supplier payments → Payments to suppliers |
| Making | Batches → Bottles made; Recipes → Recipes; Quality parameters → Quality checks |
| Stock | Stock on hand → Stock in godown; Stock movements → Stock in and out |
| Selling | Sales orders → Customer orders; Invoices → Sales; Returns → Returns; Payments → Money received; Customer accounts → Customer balances; Containers → Bottles with customers |
| Delivery | Loads → Salesman loads; Drops → Deliveries; Shortages → Salesman shortages |
| Expenses and salary | Expenses → Expenses; Payroll → Salaries; Salary structures → Salary setup; Salary advances → Advances; Commission → Commission |
| Reports | Reports → Reports |
| Setup | Master data → Setup (Products, Prices, Raw materials, Customers, Suppliers, Employees, Vehicles, Warehouses → Godowns) |
| For accountant | Journal entries, Chart of accounts, Periods → Month closing, Trial balance, Profit and loss → Profit and loss, Balance sheet, Reconciliation → Ledger check, Audit log → Activity log |
| Other | Website enquiries → Website messages; Users and settings |

"For accountant" and "Other" are collapsed by default.

### 3. Page titles and buttons

Every list, create, edit, detail and report page opened from the sidebar uses
the same name as its menu link (for example "Stock received", "New stock
received", "Bottles made"). Action buttons use plain verbs ("Save", "Approve",
"Receive stock", "Mark bottles made"). Where a page title is also asserted in
an existing test, the test is updated to the new wording, never weakened.

Report titles:

| Old | New |
| --- | --- |
| Sales and gross margin | Sales and profit |
| Receivables ageing | Money to collect |
| Payables ageing | Money we owe |
| Route settlement | Salesman cash check |
| Stock on vehicles | Stock in vehicles |
| Production | Bottles made |
| Stock movement summary | Stock in and out |
| Expenses by category | Expenses by type |
| Employee cost | Staff cost |
| Account ledger | Account details |
| Posting rules | Posting rules (accountant only, unchanged) |
| Accounting periods | Month closing |
| Ledger reconciliation | Ledger check |

"Profit and loss" keeps its name, because the page accepts any date range; a
title such as "Profit this month" would be false for most ranges. The
dashboard does not show a profit figure.

### 4. Wording table

A single English glossary of old → new names is kept in
`docs/plain-wording.md` so later screens use the same words.

## Constraints

- Django 5.2 templates, existing CSS tokens and components; no new
  dependencies, no JavaScript framework.
- CSP stays strict (no inline scripts or styles).
- Must work at 375 px width.
- Accessible: real links and buttons, headings in order, text not only colour
  for warnings.
- Tests, `ruff check`, `ruff format --check` and `makemigrations --check` must
  pass. No migrations are expected; if a label change would create one, it is
  out of scope.

## Left to the builder

- Exact card layout and CSS, within the existing design tokens.
- Which existing list or report each card links to when two fit.
- The exact verb on each action button, following the wording table.
