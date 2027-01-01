# Progress Log

## 2026-11-30 — Session 1

### Setup

- Saved the engineering standards to the project `CLAUDE.md`.
- Created the planning files.
- Created `.venv` and installed these pinned packages:

  | Package | Version |
  | --- | --- |
  | Django | 5.2.19 |
  | django-environ | 0.14.0 |
  | django-axes | 8.3.1 |
  | psycopg | 3.3.9 |
  | whitenoise | 6.12.0 |
  | ruff | 0.17.6 |

### Sprint 1 foundation

- Built these apps: `core`, `accounts`, `audit`, `dashboard` (see `task_plan.md` Phase 1).

### Website first release

- Built the `website` app with five pages and the enquiry form (see `task_plan.md` Phase 2).

### Verification

| Check | Result |
| --- | --- |
| `manage.py test` | 65 tests: OK, 1 skipped (the PostgreSQL-only trigger test) |
| `ruff check` | Clean |
| `ruff format --check` | Clean |
| `makemigrations --check` | No missing migrations |
| `check --deploy` with production settings | Only the deliberate HSTS subdomain and preload warnings |
| `collectstatic` with the manifest storage | Succeeded |

Browser preview:

- **Database.** The preview used a throwaway scratchpad database, not the project database.
- **Website pages.** Viewed Home, Products and Process at desktop width; the browser console showed no CSP errors.
- **Mobile.** Viewed the home page at 375 px and opened the mobile menu.
- **Enquiry form.** An invalid phone number showed the accessible error; a valid submission showed the confirmation message.
- **ERP.** Signed in, then viewed the dashboard, the enquiries list and the audit log.

### Fixed during the preview

- Icon tiles were invisible on ice-blue sections.
- The logo tile was invisible on dark backgrounds.
- "Change password" was underlined in the ERP sidebar.

### Version control

- Initialized git on `main`, with a repository-local author identity (no global git config changed).
- Committed the work as one commit per change: spec documents, governance files, project foundation, accounts, audit log, dashboard shell and website.
- No remote has been added and nothing has been pushed.

## 2026-11-30 — Sprint 2 (master data)

### What was built

- Shared CRUD framework (`apps/core/crud.py`, `apps/core/forms.py`), a code field, validators and generic templates.
- Seven new apps: `catalog`, `materials`, `suppliers`, `customers`, `employees`, `delivery` and `inventory`.
- A PostgreSQL exclusion constraint against overlapping prices.
- Master-data permissions in `roles.py`, and a "Master data" section in the sidebar.
- `phone_validator` moved from `website/forms.py` to `core/validators.py`, so customers, suppliers and employees reuse it.

### Verification

| Check | Result |
| --- | --- |
| Tests | 124: OK, 2 skipped (PostgreSQL-only) |
| `ruff check` and `ruff format --check` | Clean |
| `makemigrations --check` | Clean |

Browser preview, using the throwaway scratchpad database:

- Created a unit.
- Created a product with a variant, then edited it with the blank extra row present.
- Created a price; an overlapping price was rejected with a clear message.
- The started price showed as locked.
- The audit log showed the create and update events.

### Fixes during the sprint

- **Role tests.** They assumed the Salesman role had no permissions. They now check that every role has exactly its mapping, and that no role can delete.
### Version control

- Committed Sprint 2 as one commit per change.
- Created the private GitHub repository `Hazrat-Ali822/aqua-sure` and pushed `main` (remote `origin`).

## 2026-11-30 — Sprint 3 (purchasing, stock ledger, production)

### What was built

- **Core:**
  - gap-free document numbers (`DocumentSequence`)
  - decimal rounding helpers
  - an immutable-model base
  - PostgreSQL append-only triggers
  - generic document detail and action views
- **Apps:**
  - `inventory`: stock ledger and balances, plus their screens
  - `purchases`: purchase orders and goods receipts
  - `production`: quality parameters, recipes, batches and quality checks
- **Roles and sidebar:** Purchasing, Production and Inventory sections.

### Verification

| Check | Result |
| --- | --- |
| Tests | 180: OK, 4 skipped (PostgreSQL-only: concurrency, triggers, price overlap) |
| `ruff check` and `ruff format --check` | Clean |
| `makemigrations --check` | Clean |

Browser preview, using the throwaway scratchpad database:

1. Created purchase order PO-000001 (total PKR 4,450.00 calculated on the server) and approved it.
2. Received 600 accepted and 40 rejected; the receipt cost was PKR 2.40 per unit.
3. Created and approved a recipe.
4. Planned and completed a batch of 200 (195 accepted, 5 rejected). Material cost was PKR 484.80, or PKR 2.4862 per accepted unit.
5. Checked the stock on hand screen.

### Fixed during the sprint

- **`CodeField` migrations.** `CodeField(unique=False)` was serialised without `unique`, which made recipe codes unique in the database. `deconstruct()` now always records `unique`.
- **Stock value rounding.**
  - Deriving value as quantity × rounded average cost left a 1-paisa difference: PKR 1,440.01 against PKR 1,440.00 actually spent.
  - Balances now store their exact total value, and the preview shows PKR 1,440.00.
- **Table styling.** Row headings inside table bodies showed in upper case; they are now styled as normal text.
### Version control

- Committed Sprint 3 as one commit per change and pushed `main` to the private GitHub repository.

## 2026-11-30 — Sprint 4 (sales, payments, containers, routes)

### What was built

- **Inventory:** paired stock transfers between locations; sale, sales-return and shortage movement types.
- **Catalog and customers:** container types, a container type on each returnable size, and a price list on each customer.
- **Apps:**
  - `sales`: sales orders, counter sales, invoices with cost snapshots, sales returns
  - `payments`: customer receipts, allocation to invoices, credit-limit check, customer account screens
  - `containers`: customer container ledger, holdings and owner adjustments
  - `route_sales`: loads, issue and top-up, salesman acceptance, planned and spot drops, check-in, cash settlement, salesman shortages and waivers
- **Core:** a generic posting-form template for line-entry screens, and a hook for annotated list queries.
- **Roles and sidebar:** Sales and Routes sections.

### Verification

| Check | Result |
| --- | --- |
| Tests | 241: OK, 4 skipped (PostgreSQL-only) |
| `ruff check` and `ruff format --check` | Clean |
| `makemigrations --check` | Clean |

The load-to-settlement integration test follows the SRS example: 200 loaded (150 plus a 50 top-up), 170 sold to 12 customers including one spot sale, then 25 good, 3 damaged and 2 short. The cash shortage is PKR 500 and the bank transfer is excluded from the cash.

Browser preview, using the throwaway scratchpad database:

1. Created load LD-000001 and issued 100 bottles; the salesman accepted it.
2. Recorded a spot drop of 20 bottles with PKR 1,200 cash. Invoice SI-000001 was PKR 2,400, with PKR 1,200 still due, and the customer then held 20 bottles.
3. Check-in rejected a count of 79 against 80 left on the van. The correct count of 75 good, 3 damaged and 2 short was accepted; the short bottles were charged at cost (PKR 4.97).
4. Settled cash: PKR 1,100 handed over against PKR 1,200 expected, so a PKR 100 cash shortage was recorded.
5. Total finished-goods value was PKR 430.11. This equals the batch cost of PKR 484.80, less PKR 49.72 sold and PKR 4.97 short.
6. At 375 px width, the drop form fits without horizontal scrolling.

### Fixed during the sprint

- **Returns.** The good and damaged lines of one return were each checked against the full returnable quantity, so together they could exceed it. They now share it.
- **Second click on a posting screen.** A repeated submission of a planned drop, check-in or settlement now returns to the load instead of showing an error or a missing page.
- **Customer form tests.** They now send the new price-list field, as a browser does.
- **Phone layout.** Line-entry tables were too wide for a 375 px screen.
- **Breadcrumb.** The customer account page's breadcrumb now reads "Customer accounts".

### Version control

- Committed Sprint 4 as one commit per change and pushed `main` to the private GitHub repository.

## 2026-12-01 — Sprint 5 (accounting, expenses, payroll, commission)

### What was built

- **`accounting`:**
  - a seeded, editable chart of accounts, and a posting-rule map
  - monthly periods with close and an owner-only reopen
  - immutable double-entry journals with reversal, and manual journals
  - trial balance, profit and loss, balance sheet, account ledger and a ledger reconciliation screen
- **Journals from earlier documents**, posted inside each document's transaction:
  - goods receipts, production batches, stock adjustments and their reversals
  - sales invoices, sales returns and customer receipts
  - load check-in shortages, cash settlement and shortage waivers
- **Supplier payments** against accounts payable, with supplier balances.
- **`expenses`:** categories and expenses with approval. An expense is paid now, recorded as payable and paid later, or paid from a salesman's route cash. Approved route expenses reduce the cash expected at settlement.
- **`payroll`:**
  - salary components and effective-dated salary structures, and salary advances
  - monthly payroll: preparation, editing, approval and a single payment
  - recovery of salesman shortages and advances through payroll
- **`commission`:** plans and rules, salesman assignments, auditable calculations with return reversals, approval, and inclusion in payroll.
- **Roles and sidebar:** Accounting and Payroll sections; supplier payments under Purchasing.

### Verification

| Check | Result |
| --- | --- |
| Tests | 318: OK, 5 skipped (PostgreSQL-only) |
| `ruff check` and `ruff format --check` | Clean |
| `makemigrations --check` | Clean |

The reconciliation tests compare every control account with its source records after each kind of document. The accounts compared are:

- inventory
- receivables and payables
- salesman cash
- employee shortages and advances
- payroll payable and expenses payable

The SRS 6.6 cash example now runs with its fuel expense: PKR 37,500 collected, PKR 1,500 fuel, PKR 35,500 handed over, giving a PKR 500 shortage.

Browser preview, using a throwaway scratchpad database seeded through the services:

1. The reconciliation screen showed every account in agreement.
2. Profit and loss:
   - revenue PKR 13,200
   - cost of goods sold PKR 4,950
   - fuel PKR 1,500
   - net profit PKR 6,750
3. The balance sheet balanced at PKR 29,250.
4. The salesman's payroll had a basic salary of PKR 30,000 and commission of PKR 644 (2% of PKR 7,200 plus a PKR 500 target bonus). It recovered PKR 290 of shortages, leaving a net pay of PKR 30,354.
5. The payroll journal was correct, and the books still reconciled after approval.
6. At 375 px width, the payroll edit form fits the screen: its tables scroll inside their frames. The browser console showed no errors.

### Fixed during the sprint

- **Container constraint.** It was built from a frozenset, so its order changed between runs and `makemigrations --check` sometimes reported a change. It is now sorted.
- **Hidden labels on phones.** Hidden labels inside wide line tables widened the page on phones. The table frame now contains them.
- **Route expenses** larger than the cash left on the load are now rejected.
- **Commission-only salesmen** now get a payroll.
- **Report filters** now show the dates the report used.

### Independent review

A separate review of the Sprint 5 diff found these issues, all fixed with regression tests:

- **Commission reversal after a plan change.** A return made after the salesman changed plans reversed nothing, or reversed in the wrong units. Returns now reverse the original line under its own plan, basis and rate.
- **Stock adjustment reversal.** Reversing a stock-in adjustment after the average cost changed left the inventory account different from stock value. The reversal now posts the real value moved, and books the difference as an inventory gain or loss.
- **Journal number locking.** Locking the journal number row could deadlock on PostgreSQL against other document counters taken in the opposite order. Journal numbers now come from a lock-free sequence.
- **Expense edit and approval.** An expense edit saved at the same moment as its approval could turn it back to draft. The edit now locks the row and checks it is still a draft.
- **Posting before a closed month.** A posting could land in a month earlier than a closed one. Closed months now run unbroken from the start, and nothing posts before them.
- **Payroll payment date.** A payroll could be paid before the date it was booked. The accrual is now dated on approval, or on the month end if that is earlier, and payment cannot be earlier than the accrual.

Three findings are policy questions and are recorded under "Sprint 5 assumptions" in `findings.md`:

- maker-checker on expenses
- how statutory deductions are posted
- purchase tax in payables

### Version control

- Committed Sprint 5 as one commit per change and pushed `main` to the private GitHub repository.

### Test deployment preparation

- Added `config.settings.staging` for the PythonAnywhere free plan on SQLite, and a step-by-step guide in `aquasure/README.md`.
- Ran the guide's commands with the staging settings on a throwaway database:
  - **Deploy steps:** `migrate`, `createcachetable`, `sync_roles` and `collectstatic` succeeded.
  - **`check --deploy`:** only the two expected warnings (HSTS, and the HTTPS redirect left to the host).
  - **Pages over HTTPS:**
    - the website and the sign-in page returned 200
    - an ERP page redirected to sign-in
    - the hashed stylesheet loaded
    - an unknown host name got 400
- The full test suite also passes with SQLite's immediate transaction mode: 318 tests, 5 skipped.

## 2026-12-01 — Sprint 6 (reports, audit review, testing, deployment)

### What was built

- **`reports` app:** nine reports with CSV download and permissions by role:
  - sales and gross margin
  - receivables ageing and payables ageing
  - route settlement and stock on vehicles
  - production and stock movement summary
  - expenses by category and employee cost
- **Audit review:** filters (action, user, record type, dates), an event detail page and CSV export.
- **`check_ledger` management command:** reconciliation that exits with an error if anything differs.
- **Deployment files:** `aquasure/deploy/` holds the Gunicorn systemd unit, Nginx site, backup script and restore drill script.
- **Checklists:** `docs/uat-checklist.md` (role-by-role acceptance steps) and `docs/production-checklist.md`.

### Testing

| Check | Result |
| --- | --- |
| Tests | 339: OK, 5 skipped (PostgreSQL-only) |
| `ruff check` and `ruff format --check` | Clean |
| `makemigrations --check` | Clean |
| `check --deploy` (production settings) | Only the deliberate HSTS subdomain and preload warnings |
| Security sweep (every ERP URL, 3 kinds of user) | Passes after the fixes below |
| SQLite restore drill (preview and volume databases) | Row counts match, integrity ok, all accounts reconcile |

**Performance.** A throwaway database was seeded through the real services with 40 days of trading:

- 3 salesmen, 1,800 drops and 1,500 counter sales
- 3,300 invoices
- 6,146 journal entries with 18,895 lines

Every control account still reconciled. Measured on SQLite with the test client:

- **Lists and reports:** 11–59 ms, with 3–6 queries each.
- **Reconciliation:** 54 ms.
- **Cash ledger:** 341 ms for about 1,000 lines.

### Fixed during the sprint

- **Record existence leak.** The expense pay, payroll edit and payroll pay screens looked up the record before the sign-in and permission checks. Signed-out visitors could tell which numbers existed. The record is now loaded after the checks.
- **Reports index.** It answered 405 instead of 403 to a POST from a user with no reports.
- **Stock on hand crash.** The page crashed for a superuser once any stock existed, because it linked to a stock edit page that does not exist. Lists now offer only links to pages that exist.
- **Stock on hand queries.** The page ran one query per product row (N+1). It now has a fixed query count, and a regression test guards it.
- **Expenses report.** Its annotation name clashed with a field name.

### Not done (needs the owner or a server)

- UAT on PythonAnywhere and sign-off.
- PostgreSQL test run and restore drill (no PostgreSQL credentials on this machine).
- Production server setup and the production checklist.

### Version control

- Committed Sprint 6 as one commit per change and pushed `main` to the private GitHub repository.

## 2026-12-01 — Phone menu

- On phones, the ERP sidebar is now a top bar with a "Menu" button (Sprint 1 follow-up). Route staff see the page content at once instead of scrolling past the full menu.
- The first version opened the menu below the top bar and pushed the page down. On the owner's request it is now a drawer that slides in from the left over the dimmed page.
- Tests check the markup: the button controls the menu and starts hidden, the drawer has a labelled close button and a hidden backdrop, and the script is an external file. The full suite passed: 342 tests, 5 skipped.
- Browser check:
  - **375 px:** the drawer starts closed and its links can't be focused. The button opens it, sets `aria-expanded` and moves focus to the close button; the page behind is inert and does not scroll. The close button, a tap on the dimmed page and Escape each close it and return focus to the button. A link in the drawer opens its page. The page does not scroll sideways.
  - **Widening to 1280 px with the drawer open:** the drawer closes and the page is no longer inert; the sidebar is unchanged.
  - **Console:** no errors.
- **Fixed during the check:**
  - On short pages, the phone top bar grew to share the empty screen space; it now keeps its own height.
  - Focus did not reach the close button on opening, because the drawer only became visible after its transition. It now becomes visible at once when opening.
- **Found, not fixed:** error flash messages show in the success style (recorded under Known follow-ups in `findings.md`).

## 2026-12-01 — Flash message styles

- Error flash messages now show in the red error style with `role="alert"` instead of the green success style (from Sprint 1). Info and warning messages use the neutral info style.
- New tests render the shell with an error, a success, an info and a warning message and check each one's style and role, and check that message text is escaped. The style test failed on the old template, as it should. The full suite passed: 344 tests, 5 skipped.
- Browser check: opening the stock issue page of a settled load showed "LD-000001 is settled." in the red error style. Console: no errors.

## 2026-12-01 — Folding sidebar groups

- On the owner's request, each sidebar group now starts closed and opens when its heading is clicked; the group holding the current page starts open. Desktop and the phone drawer both use it.
- Tests: the nine groups render closed on the dashboard; for every `nav_key` in the template only the group holding that page is open; `one_of` matches whole keys only. The full suite passed: 347 tests, 5 skipped.
- Browser check:
  - **1280 px:** on the dashboard every group was closed. Clicking "Sales" opened it, and its "Invoices" link opened the invoices page with Sales open and Invoices highlighted.
  - **375 px:** on the loads page the drawer showed only Routes open, with Loads highlighted. The page does not scroll sideways.
  - **Console:** no errors.

## 2026-12-05 — Simple dashboard and plain wording

- The owner of the business is not an accountant, so the dashboard and wording were simplified without changing any business rule (see `task_plan.md` Phase 8).
- New `apps/dashboard/metrics.py` (read-only aggregate queries) and `apps/reports/queries.py` (`total_receivable()`, equal to the receivables report total).
- Product quantities on the dashboard are never added across variants and use "units", the same unit as the stock list.
- Each task was reviewed separately, then the whole branch was reviewed; its findings were fixed and re-reviewed.
- Checks: full suite 381 tests OK (5 PostgreSQL-only skipped); `ruff check` and `ruff format --check` clean; `makemigrations --check` reports no changes.
- Browser check on a throwaway database seeded through the services:
  - **Owner, 1280 px:** all cards show; "20 fewer than planned", "used more than planned" and "Below minimum" warnings appear; money to collect (PKR 9,000.00) equals sales minus money received.
  - **Owner, 375 px:** cards stack; the page does not scroll sideways.
  - **Storekeeper:** sees stock received, stock in godown and needs attention only; no money figures.
  - **Page markup:** no inline styles or scripts on the dashboard.
- **Not changed (agreed scope):** form field labels; "drop" wording in route-page section titles, columns and messages; back links on detail pages that come from model names; the "Stock movements" related link on the stock page.
- Nothing is committed yet; the user has not approved commits.

## 2026-12-05 — Plain form labels and the account bar

- Daily forms now use the plain words in `docs/plain-wording.md` ("Form labels" section), with label and help-text changes only; no migrations.
- "Mark bottles made" error now reads "Good bottles plus bad bottles must equal bottles made."; Receive stock columns read "Good quantity" / "Rejected quantity"; Money received reads "Put towards open bills" / "Bill".
- Name, Change password and Sign out moved to a `header.app-topbar` at the top right, outside `<main>` so the skip link lands on the content. The phone drawer makes the top bar inert while open.
- Each task was reviewed, then the whole change; a review found the drawer did not cover the new top bar, which is fixed and tested.
- Checks: full suite 392 tests OK (5 PostgreSQL-only skipped); `ruff check` and `ruff format --check` clean; `makemigrations --check` reports no changes.
- Browser check on the local database: desktop and 375 px; Money received shows the bill wording; with the drawer open the top bar and page are inert, and both return on close; no sideways scroll.
- Local only (not committed): demo data loaded into `aquasure/db.sqlite3` through the posting services; `check_ledger` reports all accounts reconcile.

## 2026-12-06 — Profit and production

- Owner walk-through found: no "can make" figure before planning, no place for a shortfall reason, no material sanity check, and costs, sales and profit spread over three pages.
- Built (see `task_plan.md` Phase 10): capacity table and warning on the plan form; "Why fewer?" and the material check on "Mark bottles made" (migration `production.0002_batch_shortfall`, additive); the "Profit and production" page and "Profit this month" dashboard card; plain words on batch, receipt and sale pages.
- Profit uses only `profit_and_loss()`, so it equals the accountant's Profit and loss report; per-product sales use the sales report's netting with a reconciling line to the ledger.
- Each task was reviewed, then the whole plan; no Critical or Important findings remained.
- Checks: full suite 447 tests OK (5 PostgreSQL-only skipped); ruff clean; `makemigrations --check` clean.
- Browser check on the local database: plan of 100 with 6 possible showed the warning; plan of 6 saved; completion with 4 made blocked until "Power cut" was chosen; the reason shows on the batch and on the new page; page profit 61,560.00 − 33,725.22 − 6,500.00 = 21,334.78 and the product totals match.

## 2026-12-06 — Wording and small fixes after profit and production

- "1 bottle" singular in the capacity table and warning; "Cost each" and receipt cost show "PKR" with a note that totals use the exact cost; receipt and order pages say Godown / Good / Cost each / Value of good quantity; completion form says "Should use"; plan messages and button say "Plan … cancelled", "Cancel plan", and "The bottles for plan … are already saved, or the plan was cancelled."
- "Plan anyway" appears only with the capacity warning; `complete_batch` refuses a shortfall note over 255 characters.
- Checks: full suite 454 tests OK (5 PostgreSQL-only skipped); ruff clean; `makemigrations --check` clean. Browser check of the plan form, a completed batch and a receipt page on the local database.

## 2026-12-06 — Workflow test guide

- Walked the whole workflow in the browser on a fresh database: setup, order and receipt, capacity warning, plan and completion with a shortfall reason, sale with part payment, later payment, expense with approval, salesman route (sign-in, load, accept, delivery, check-in with a short bottle, cash settlement), supplier payment. Every figure on Home, Profit and production, Customer balances and Money we owe matched the hand calculation; `check_ledger` reported all accounts reconcile.
- Wrote `AQUA_SURE_Test_Guide.pdf` (built by `source/build_test_guide.py`): commands for a separate test database on port 8001, every form with the values to enter, and the figures each screen should show.
- Wording issues found (no effect on figures), listed in the guide's last section: "Add ..." headings on setup forms, "Record payment" / "Payment ... recorded", "drop" in route messages, "Posted" statuses, three-decimal planned material on Home, and a salesman's Home saying "no work areas".

## 2026-12-06 — Wording pass from the test walk-through

- Setup lists and forms say "New ..." instead of "Add ..."; the shared CRUD view has a `record_name` for plain names in headings and messages (godown, order to supplier).
- Godown form: "Godown type", "Default godown". Money received starts on a "Money received" screen, saves with "Save money received" and says "Money received and saved (RCT-...)". Supplier payments say "Save payment", "Payment to supplier saved (SP-...)" and status "Paid"; stock received status "Received". Route messages say "deliveries" / "Delivery saved (DL-...)".
- Home shows material and bottle figures without trailing zeros (one decimal at most) and offers a "Salesman loads" button to anyone who can see loads, so a salesman's Home is no longer empty.
- Test guide (`AQUA_SURE_Test_Guide.pdf`, v1.1) and `docs/plain-wording.md` updated to the new words.
- Checks: full suite 461 tests OK (5 PostgreSQL-only skipped); ruff clean; `makemigrations --check` clean. Browser check on the local database: godown list and form, Money received screen, Home buttons and material figures; no console errors.

## 2026-12-08 — Staff sign in button in the website top menu

- The owner could not find the sign-in on the home page (it was only in the footer). Added a "Staff sign in" outline button beside "Request Delivery" in the website header (`templates/website/_header.html`, `.nav-actions` in `website.css`); the footer link stays.
- The header's phone-menu breakpoint moved from 880px to 1020px, because the two buttons wrapped the menu between those widths.
- Local run set up on this machine with Python 3.12 (3.10 is not installed) and SQLite; `.claude/launch.json` added for the preview server.
- Checks: full suite 462 tests OK (5 PostgreSQL-only skipped); ruff clean. Browser check at desktop, 1024px, 1000px and 375px (menu open); no console errors.

## 2026-12-08 — Filters apply on their own, no button

- The owner asked that list filters (Active / Inactive / All, search and the like) show their result as soon as they are chosen, with no "Apply" / "Search" button to press.
- `app.js`: in a `form[data-auto-submit]`, a dropdown submits on change, and a search or date box submits 0.6 s after the typing stops (the cursor is put back after the reload). The submit button is hidden but stays the form's default, so Enter works. Without JavaScript the button stays.
- The attribute is on all six filter bars: the shared list page (`masterdata/list.html`), Website messages, Profit and production, the reports, the accounting reports and the Activity log.
- Checks: full suite 464 tests OK (5 PostgreSQL-only skipped); ruff clean. Browser check on a throwaway SQLite database (port 8001, since deleted): Customers list — status dropdown and typed search apply on their own, button gone, no console errors. The date boxes on the reports were not walked in the browser.

## 2026-12-08 — Staff sign in button removed again

- The owner asked to take the "Staff sign in" button back out of the website top menu. Header template, `website.css` (including the 880px breakpoint) and the test are back to how they were; the footer link is the sign-in link.
- Checks: full suite 463 tests OK (5 PostgreSQL-only skipped); ruff clean.

## 2026-12-08 — Filters apply on their own

- List filters (Active / Inactive / All, search, dates) apply as soon as they are chosen or typed; the Apply / Search / Show / Filter buttons are hidden (`form[data-auto-submit]` in `app.js`; typed boxes wait 0.6 s and keep the cursor). Without JavaScript the buttons stay.

## 2026-12-10 — Screen review and water theme

- Wrote `AQUA_SURE_UI_Review.pdf` (`source/build_ui_review.py`): eight recommendations from a walk through all 43 menu screens at desktop and phone width. The owner asked for all of them plus a water-company look.
- Water theme (`app.css`, "Water theme" section): light ice background, sidebar wave, page headers as a light water ribbon with a wave, aqua line on cards, drop markers on section headings, Home welcome banner with a water drop, quick actions with icons in Aqua (dark blue stays on the website hero and footer).
- Wording: plain words in list descriptions, columns, buttons and empty messages; one button rule ("New …" to make a record). See `docs/plain-wording.md`, "Third pass". Accountant screens keep their words.
- Dates: one format, 8 Dec 2026 / 8 Dec 2026, 14:14 (`apps/core/formats.py`, `DATE_FORMAT`); CSV and date boxes keep ISO.
- Forms: dropdowns start "Choose a …"; number arrows step by whole numbers (`step="any"`); a quantity may have only the decimals its unit allows (whole numbers for pieces) on raw materials, recipe rows and order rows; item rows have "Add another …" (`app/_subform.html`), and new rows have no Delete box; New sale shows each line's price and the total at today's prices (`sale_price_table`; the saved sale still prices on its date).
- Lists: whole row opens the record; short values stay on one line; more than two extra page links go into a "More" menu; Website messages filter moved under the title.
- Phones: account links moved into the menu; filters behind a "Filters" button; list rows show as cards.
- Printable bill: "Print bill" on a sale page opens `sales/invoice_print.html` (print or save as PDF).
- Test guide v1.2: "New expense" and "New payment to supplier".
- Checks: full suite 471 tests OK (5 PostgreSQL-only skipped); ruff clean; `makemigrations --check` clean. Browser check on a copy of the local database (deleted afterwards): Home, Products, New sale (prices, total, Add another item), sale page, bill, Sales list as phone cards, phone menu and Filters button; all 43 menu pages and 6 new-record forms open with no dashes in dropdowns; no console errors.
- Local runserver kept old styles in the browser (the owner saw the phone-menu account links on desktop and an unthemed sidebar). Stylesheet and script links now go through `{% asset %}` (`core/templatetags/navigation.py`), which adds `?v=<file change time>` when DEBUG is on; staging and production already use fingerprinted names. Full suite 473 tests OK; ruff clean.
- Sign-in and Change password have a "Show password" tick box (`registration/_show_password.html`, `app.js`); the boxes go back to dots before the form is sent. Without JavaScript the tick box stays hidden. Full suite 474 tests OK; ruff clean; checked in the browser on the sign-in page.

## 2026-12-10 — Menu and back-link fixes

- Opening a sidebar group scrolls it into view (`app.js`, `details.app-nav-group` toggle).
- The "More" dropdown is gone. A list page's extra links (`related_links`) now show in the top bar next to the account links (`app/shell.html`, `.topbar-links`). On phones the top bar shows only when the page has its own links.
- Every page opened from those links has a back link in the top bar: `back_link = (label, url name, permission)` on `RecordListView` (`back_link_context` in `core/crud.py`), also set on Posting rules and Supplier balances. The link is left out when the user may not open the target.
- The small breadcrumb above page titles is replaced everywhere by the same top-bar back link (`app/_topbar_back.html`, `{% block topbar_links %}` in 8 templates); `.breadcrumb` CSS removed.
- Tests: `core/tests/test_back_links.py` (new); three older tests that looked for the breadcrumb markup now look for the top-bar link. Full suite 479 tests OK (5 PostgreSQL-only skipped); ruff clean.
- Wrote `AQUA_SURE_Change_Report.pdf` (`source/build_change_report.py`; needs reportlab, which is in the system Python, not the project venv).
- Not walked in the browser: the pages need a login the assistant cannot enter. The owner is checking them locally.

## 2026-12-10 — Role permission count

- `sync_roles` printed "152 permission(s)" for Owner / System Admin although the role gets 150. The owner's list in `apps/accounts/roles.py` named two permissions twice (`sales.view_salesorder` and `route_sales.view_salesmanload`), because "view all sales" and "manage sales orders and loads" both include them. The role itself was always right, since `group.permissions.set()` ignores repeats; only the printed count was off.
- `ROLE_PERMISSIONS` now drops repeats and keeps the order, built from `_ROLE_PERMISSION_LISTS`, so overlapping bundles are safe to combine and the printed count is real. The other nine roles are unchanged.
- Tests (`accounts/tests/test_roles.py`): no role lists a permission twice, and the count `sync_roles` prints equals what each role receives. Both failed before the fix (152 != 150, Owner only). Full suite 481 tests OK (5 PostgreSQL-only skipped); ruff clean.
- The local `db.sqlite3` was migrated and `sync_roles` was run on it on the owner's request (14 migrations applied, backup beside it, `check_ledger` clean); nothing in this fix touches that database.

## 2026-12-10 — README update steps for the test site

- Running the update steps on PythonAnywhere, `git pull` stopped at "Username for 'https://github.com'", because the repository is private and the server does not save the token. The commands pasted after it landed in the sign-in prompts.
- README step 7 ("Update after a push") now says that `git pull` asks for the username and a read-only token, to run the pull on its own, and then to run the remaining steps as one `&&` line, which stops at the first failure and ends with `check_ledger`.

## 2026-12-10 — Aqua Sure logo

- New logo (Crystal Cyan drop on a Deep Ocean tile, "Aqua Sure" in title case; first drawn in the label's purple, changed to the site colours on the owner's request) in the header, footer, sign-in and locked-out pages, app sidebar, printed invoices and the favicon. Redrawn as SVG from the owner's photo of the bottle.
- Test: `website/tests/test_website.py` checks the drop and the name "Aqua Sure" in the header and footer, and that the label's purple is not used. Checked in the browser at desktop width (home page header and footer, sign-in page); the sidebar and invoice use the same `brand-mark`, so they were not opened separately.

## 2026-12-10 — Phone number on the website

- Phone 0349 1804120 is the default `BUSINESS["phone"]` (a blank `BUSINESS_PHONE` in `.env` also falls back to it, so the test site needs no `.env` edit). It shows in a new "Call us" bar above the header, the footer, the contact page and printed invoices, and dials when tapped.
- Tests: `website/tests/test_website.py` (the number is on every public page; the old "hidden when not configured" and "configured" tests now set `BUSINESS` explicitly) and `core/tests/test_core.py` (`business_phone_url`). Checked in the browser at desktop and 375 px width: no sideways scroll. Full suite 487 tests OK (5 PostgreSQL-only skipped); ruff clean.

## 2026-12-11 — Installable and offline app, step 1

- New app `apps/offline`: `/app/manifest.webmanifest`, `/app/sw.js` (service worker, scope `/app/`, public pages' scope untouched) and `/app/offline/`. `static/js/pwa.js` registers the worker, saves the menu pages once after sign-in (again after 6 hours) and shows a status line. Icons (192, 512, maskable 512, iPhone 180) come from `source/build_app_icons.py`, drawn from the logo with no extra packages.
- Pages: network first, saved copy when the server cannot be reached (banner with the save time); files under `/static/` saved copy first. Pages showing a message or form errors are not saved. Sign-in, sign-out and password pages are never saved. Sign-out and reaching the sign-in page delete every saved page.
- A form sent without a connection is refused without losing what was typed (the browser is offline, or the worker answers "Not sent" when the server is down).
- Checked in the browser on the scratch database with the server stopped: a saved page opens with the banner, an unsaved page shows "No connection", a sent form gets "Not sent", the offline notice keeps typed text, and sign-out deleted the 42 saved pages and the "saved" time. Install itself (the browser's Install button) was not tried here; the manifest, icons and worker are what Chrome and Edge check.
- Not done yet: saving entries for later and sending them by themselves (step 2), background refresh (step 3), PIN lock (step 4). Decisions needed from the owner and accountant are in `findings.md` and `docs/offline-design.md`.
- Tests: `apps/offline/tests/test_offline.py` (13): manifest and icons, worker paths equal the real URLs, never-saved pages, install links, no install links on the public website. The security sweep (`core/tests/test_security_sweep.py`) now lists the three install files as the only public pages under `/app/` and checks they can only be read (GET 200, POST 405). Full suite 501 tests OK (5 PostgreSQL-only skipped); ruff clean; no migrations.

## 2026-12-11 — Installable and offline app, step 2 (new entries only)

- A form that adds a record is kept on the device when the server cannot be reached (no internet, server down, or the sign-in ended). It appears under "Waiting to send" (new menu item, with a count) and is sent by itself: when the page loads, when the internet returns, on a timer with back-off, and by Background Sync where the browser has it. A "Send now" button tries at once.
- Server (`apps/offline/middleware.py`, model `OfflineEntry`, migration `offline.0001`): an entry carries its own number; the view runs unchanged inside one transaction with the row that records the number, so a repeat posts nothing and returns the first answer, and a refused entry leaves no row. The answer is JSON: sent, refused (with the reasons), sign-in needed, or try again. Month close and payroll steps are refused by the server even if sent. New public `outbox.js` and session answer under `/app/`.
- Device: queue in IndexedDB shared by pages and the worker (`apps/offline/outbox.js`); `static/js/pwa.js` decides keep or send, warns before sign-out when entries are unsent, fixes pre-filled dates on saved copies, and saves the entry forms ahead of time (34 pages for the preview owner); `static/js/waiting.js` draws the list.
- Edits to existing records and actions are not kept yet (they keep step 1's behaviour). Marked with `data-offline` on the shared form templates.
- Checked in the browser on the scratch database: entry made with the server stopped was sent by itself after it started (one row); same entry sent twice left one row; a bad entry became "Needs attention" with the server's reason while the next one went through; an entry made after the session was ended stayed on the device and went through after signing in again; sign-out asked first; yesterday's date became today on a saved copy; the list works offline and at 375 px with no sideways scroll. Not checked: iPhone, Background Sync with every tab closed, PostgreSQL, real PythonAnywhere.
- Tests: `apps/offline/tests/test_entries.py` (27) plus path checks in `test_offline.py`; the security sweep lists the queue script and session answer as public and the Waiting page as open to any signed-in person. Results are on the next line.
- Full suite 528 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean. Nothing committed or pushed.

## 2026-12-11 — Installable and offline app, step 3a (deliveries on the road)

- The owner chose field actions before edits. A salesman can now record spot deliveries and deliveries for pre-booked orders with no internet. They wait under "Waiting to send" and are sent by themselves. The server runs the same form and `post_drop` as online, so a delivery is refused (and listed under "Needs attention" with the reason) if the load is no longer on route, the planned drop is not planned any more, the goods are not on the vehicle, or the month is closed.
- Stays online-only (refused by the server too): accepting a load, check-in, settling cash, issuing stock, edits and cancels. `rules.py` has the list of kept actions (`FIELD_ACTION_URL_NAMES`).
- Pages: `apps/route_sales/offline.py` lists, for a salesman's loads on route, the load page, the spot-delivery form and each pre-booked order's form; `pwa.js` saves them when the list changes or every 10 minutes (`?field=1` on the session answer).
- Fixes that are not specific to deliveries: the entry number now replaces the hidden one-time key of any form (two entries made from one saved page were taken for one); a quantity with no field on the delivery form is an error (online too); a saved copy gets new keys when it opens (a copy saved after its page was sent holds a used key; sent as it is, the new delivery would be taken for a repeat and lost); the phone's time (`request.offline_made_at`, 14 days to now, never before the load was accepted) dates the delivery; check-in page asks to wait for the salesman's queue.
- Browser check on a scratch database (server stopped, then started): two deliveries made from one saved copy with the same hidden key became two deliveries, two sales and one payment (sold 8 of 30), dated with the phone's time; a pre-booked delivery posted once and its repeat went to "Needs attention"; with a used key in the saved copy, a delivery for another customer sent from that page became a new delivery. The check found a bug from step 2: a field named `method` hid the form's own `method`, so the page script crashed and the entry was sent the ordinary way. Fixed in `pwa.js` (it now reads attributes only) and guarded by a test. Not checked: iPhone, Background Sync with every tab closed, PostgreSQL, real PythonAnywhere.
- Tests: `apps/offline/tests/test_field_actions.py` (23), plus changes to `test_entries.py` and `test_offline.py`; route fixtures moved to a mixin in `route_sales/tests/test_route_views.py`. Each fix was taken out in turn to check its tests fail. Full suite 553 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean (no new migration). Nothing committed or pushed.

## 2026-12-11 — Installable and offline app, step 3b (edits and fresh data)

- Edits of existing records can be kept on the device. The edit page carries a stamp of the record (`offline_basis`, its last save time); an edit sent from the device is refused when the stamp is no longer the record's, or missing, and goes to "Needs attention" with "was changed after this page was saved" (it can be somebody else's change or an earlier entry from the same page). The record is locked for the check (inside a kept entry only, because a lock outside a transaction fails on PostgreSQL). `RecordUpdateView` has `offline_basis_check = True`; `entry_mode()` allows a record-id address only for such views and for the two delivery forms. Chart of accounts, the two salary-setup edits and the two commission-setup edits are online-only (proposed); the other 20 edit forms are kept. Actions on a record stay online-only.
- Fresh data: `pwa.js` refreshes the saved pages when the device was behind (not after 6 hours, now an hour), asks every minute while behind, runs one refresh at a time (browser lock), and shows "Saved pages updated …" with a "Refresh now" button in the menu (`shell.html`, `app.css`). The worker (version v3) marks answers from saved copies with `X-From-Saved-Copy`; the saved-time keys moved to v3 and the field-page keys to v2 so older copies are saved again.
- Browser check on a scratch database (server stopped and started; 375 px for the menu): a kept edit refused after someone else changed the record, the record left as the other person had it; a clean kept edit sent and applied; one refresh on return; an open page noticed the server's return within a minute; "Refresh now" worked and failed honestly with the server down. Advisor follow-up: a page the server cannot build (500, 404) no longer stops the refresh or keeps the device behind (it is skipped); 502, 503, 504 or a saved-copy answer still count as the server being away; the minute check asks "who is signed in" first; background page fetches get 30 seconds. Checked on a scratch server where one page always fails with a 500: the refresh finished, and with the device marked behind an open page ran one more refresh and stopped. Not checked: iPhone, several tabs at once, PostgreSQL, a real 502 or 503, real PythonAnywhere.
- Tests: new `apps/offline/tests/test_edits.py` (14) and `FreshDataTests` in `test_offline.py`; older tests that said edits are online-only were rewritten for the new rule. Each of the three rules (the check, the missing-stamp refusal, the lock only inside a kept entry) and the `entry_mode` rule was taken out in turn to check its tests fail. Full suite 572 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean (no new migration). Nothing committed or pushed.

## 2026-12-11 — Installable and offline app, step 4 (lock and wipe)

- Idle PIN lock: `static/js/lock.js` (a head script without defer; adds `is-locked` to the page before it is drawn). The PIN (4 to 8 digits) is stored as a salted PBKDF2-SHA-256 hash in the browser; idle time is judged from stored times and rechecked when a page comes back; all open windows lock and unlock together through the `storage` event; unlocking happens in place so typed text survives; five wrong PINs delete the PIN, fire `aquasure:wipe` (the page script deletes the saved pages and tells the worker) and leave only "Sign out"; "Forgot your PIN? Sign out" runs the page's own sign-out so the offline sign-out rules apply; the sign-in page clears the lock keys. The menu has a "Set a PIN / Change PIN / Lock now" block (`shell.html`, `app.css`).
- Wipe after days: worker v4 keeps the time of last contact in the static cache (apart from the pages), notes it on real server answers and on messages from the page, and shows saved copies only through `servedCopy()`, which deletes the pages and answers "Saved pages deleted" (503) when the time is older than `OFFLINE_WIPE_AFTER_DAYS`; it also notes the time of a wipe so the page script saves the pages again. The number of days is put into the worker by the `service_worker` view.
- Settings: `OFFLINE_IDLE_LOCK_MINUTES` (5), `OFFLINE_WIPE_AFTER_DAYS` (7), `OFFLINE_PIN_REQUIRED` (False), in `config/settings/base.py` and `.env.example`. No new migration; PythonAnywhere needs nothing new.
- Browser check on a scratch database found one bug: after a wipe the page script did not save the pages again (fixed, see above). Lock panel also checked at 375 px.
- Tests: new `apps/offline/tests/test_device_lock.py` (22); one test in `test_offline.py` updated for the number put into the worker. Four rules were taken out in turn (the note of a wipe, the age check, the page script's check of it, the wipe after five wrong tries) and each made a test fail. Full suite 594 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean; `node --check` clean. Nothing committed or pushed.

## 2026-12-14 — Daily entries on the PythonAnywhere test site, and a lighter dashboard type scale

- The owner asked for real-looking daily entries on `https://aquasure.pythonanywhere.com/app/` with testing alongside. Invented data only (placeholder phone numbers `0300-00002xx`, no CNIC or bank details), entered through the real forms in date order, 1 to 14 December 2026. Not done on purpose: user accounts, the wrong-password lock-out test (UAT 0.1), month closing, a PIN.
- Entered: units, container type, category, product AQ-19L with three prices, 4 raw materials, 2 godowns, 2 suppliers, 5 customers, 2 purchase orders and 3 stock receipts, 2 supplier payments, recipe v1 and v2, 3 production batches, 8 sales, 1 return, 9 receipts, 2 expenses (one paid from the bank, one paid later), a vehicle and an employee.
- Checked after each group: the ledger check, trial balance, balance sheet, profit and loss, Home, stock, customer and supplier balances, and the sales, receivables, payables, production and expense reports. Every figure matched the hand-worked expectation (trial balance 554,895 each side; profit 17,607.10 before the paid-later fuel expense, 8,007.10 after). A balance sheet and trial balance dated 10 December agree with the ledger although the entries were typed on 14 December. A credit sale to a cash-only customer, and a sale of more bottles than in stock, were refused with a clear message.
- Not covered: customer orders and deliveries, salesman loads (need a Salesman account), batch quality checks, stock transfers and adjustments, payroll and advances.
- Found, not fixed: (1) forms that can be kept offline sometimes say "Saved on this device. There is no connection" while the server is up (the 5 second probe in `pwa.js` is short for the free plan); the repeat then clashes with the saved record and waits under "Needs attention". (2) The damaged godown shows the product as "Below minimum" against the product's minimum. (3) The owner can create and approve the same order, recipe or expense (no second person). (4) A damaged returned bottle stays in finished goods at full cost; whether to write it off is the accountant's call. (5) The Receivables report has no date box and always shows today.
- Dashboard type scale (two commits): the app inherited the website's 17px body text. It now uses 15px with 1.5 line height; page titles, section headings and dashboard figures are smaller and one weight lighter. The stock list card now has its own inner space, figures line up on the right (also when a row wraps on a phone), and "Below minimum" is a small red tag beside the figure. Checked in the browser on a scratch database at desktop width and 375 px. Ruff check and format clean; the 36 dashboard tests pass; the full suite was not re-run for this change.

## 2026-12-14 — Fixes for two findings of the test-site run

- Slow server taken for no connection (`static/js/pwa.js`): the "who is signed in" question before a kept form was given up after 5 seconds, which a busy free-plan server often exceeds. It now says "The server is slow to answer. Waiting a little longer…" after 5 seconds (`SLOW_MS`) and gives up after 20 (`PROBE_MS`); with no connection at all the question still fails at once. `docs/offline-design.md` updated. Checked on a scratch server in the browser pane: a probe held back 8 seconds showed the slow notice at 5 seconds and then saved the unit the ordinary way (it would have been kept as "no connection" before); a probe that never answered kept the entry on the device after 20 seconds with the old message. No JavaScript test exists for this file, so it is only covered by that check and `node --check`.
- Damaged godown "Below minimum" (`apps/inventory/stock_views.py`): the stock list's Status column and its "Below minimum" filter now judge main godowns only, as Home already did. Damaged and vehicle stock shows "—". New `apps/inventory/tests/test_stock_list.py` (2); both fail without the change. Full suite 596 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean (no new migration).
- Left to the owner or accountant: maker-checker on orders, recipes and expenses; writing off a damaged returned bottle; a date box on the Receivables report. Nothing committed or pushed yet.

## 2026-12-14 — Live check after the update and a picture-led demo guide

- Live site after the owner's update: the new CSS and `pwa.js` (SLOW_MS, PROBE_MS = 20000) are served, the damaged godown now shows a dash instead of "Below minimum", and the Ledger check still reads "All accounts reconcile" with the trial balance at 554,895 = 554,895.
- New `AQUA_SURE_Demo_Guide.pdf` (30 pages, Roman Urdu with English screen names) for explaining the whole system to people who will not read English: the business flow on one page, set-up already in place, Steps 1 to 9 (order, receive, pay supplier, plan and mark bottles, sale, money received, return, expense, checks), a 10-row demo order, tips and a glossary. Built by `source/build_demo_guide.py`; `source/demo_shots.py` crops and numbers the 25 screenshots kept in `source/demo_screens/` (taken on the live test site, read-only, 14 Dec 2026).
- Facts checked in code while writing it: Mark bottles made is on a planned batch directly; a draft expense can be edited or cancelled, an approved unpaid one gets Pay (form: Paid from, Payment date, Save payment); a customer's price comes from a separate Price list field (Retail, Wholesale, Distributor), not from the customer type.
- Not in the guide: customer orders, salesman loads and deliveries, quality checks, stock adjustments, payroll, month closing (not run on the test site). The "Badlav" column of the demo order is worked out by hand, not run.
- Not covered by a screenshot: the Mark bottles made form itself (no planned batch existed; the field names come from `production/forms.py` and the result page is shown instead).

## 2026-12-14 — One-page "where do I click" map

- New `AQUA_SURE_One_Page_Map.pdf` (one A4 page, Roman Urdu with English screen names): for each daily job, the left-menu path and the buttons to press (order, receive, pay supplier, plan and mark bottles, sale, money received, return, expense, the places to look, new customer or supplier), the whole left menu at a glance, and the Home shortcuts. Built by `source/build_one_page_map.py`.
- Menu names come from `templates/app/shell.html`; button names from `add_label`, `submit_label` and the `Action(...)` labels in the views (checked 14 Dec 2026). Customer orders, delivery, payroll and the accountant screens are named in the menu strip but not walked through.

## 2026-12-14 — Form fields line up

- The owner sent a screenshot of the New order to supplier items row: "Price per unit (PKR) *" ran onto two lines and pushed its box below the others, and asked for every form to be put right. Cause: each field was label then box stacked in its own grid cell, so a long label moved only its own box.
- Fix: a field is now three parts, label, box and a note for the hint or error (`templates/app/_form_field.html`, new `.field-note`). Where the browser supports CSS subgrid, the fields of one row share the same three rows (`app.css`, "Form fields"), so a two-line label makes the label row taller for all of them and the boxes stay level; labels rest on their boxes. A browser without subgrid keeps the old stacked layout. The star is joined to the last word with a no-break space so it never sits alone on a line. On phones (600 px and narrower) an item row used to be wider than the screen; the first box now takes the whole line and the others sit two to a line.
- Checked in the browser on a scratch database: all 24 "new" forms at 1100 px (box tops equal within every row, no sideways scroll), six of them at 375 px, and Receive stock, Return goods and Money received from a customer. Tick boxes sit level with the boxes beside them.
- Tests: 2 new tests in `apps/core/tests/test_form_fields.py` for the field layout.

## 2026-12-14 — Printed sheets for the supplier and the customer

- Printed sheets: the sale already had Print bill. Added, in the same print-or-save-as-PDF style (`apps/core/printing.py`, `templates/documents/print.html`, shared head `_print_head.html` now also used by the bill): **Print order** on an order to supplier once it is approved (not on a draft or a cancelled order; the page is a 404 for those), **Print receipt** on money received, **Print credit note** on a return, **Print payment slip** on a payment to supplier. Each shows only what the other side needs: no costs, rejected or outstanding counts, journal entries or who created it. The order sheet shows discount and tax columns only when the order has them.
- The business address and email on every printed sheet come from `BUSINESS_ADDRESS` and `BUSINESS_EMAIL` in `.env` (the phone has a default); both are empty on the test site until the owner sets them.
- Tests: new `apps/core/tests/test_printed_documents.py` (9: the order button only after approval, no internal columns, discount column, permissions, receipt, credit note, payment slip, the bill head). With the form-field tests the full suite was 607 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean.
- `docs/plain-wording.md` and `task_plan.md` updated. The one-page map gained a Print aur PDF line.

## 2026-12-14 — 1 L and 1.5 L on the same chain as the 19 L bottle

- Question from the owner: are bottles made linked to stock, and do other sizes work end to end? Read in code: Mark bottles made takes the materials out of the godown and puts only the good bottles into finished stock (one stock movement each, then the journal), and the plan page already shows "What you can make now" (free material = on hand less what Planned batches hold) with a warning when more is planned than can be made. Sizes are data (a recipe per size); nothing in the code is fixed to 19 L.
- One gap found and fixed: only a returnable size had to be counted in whole units, so a 1 L or 1.5 L bottle could be planned, made, sold, returned, loaded or adjusted as 2.5. Now every size is whole units everywhere a bottle count is typed: plan and Mark bottles made (`apps/production`), sale lines, customer order lines, returns, salesman loads and deliveries, stock adjustments, and as a last guard in `StockLine.validate` (any movement of a product size). Materials such as kg keep their decimals. A whole-number box says "Enter a whole number, without decimals." The Bottles made box is prefilled as 500, not 500.000, so sending it back unchanged is accepted.
- Tests: new `apps/production/tests/test_small_sizes.py` (5: capacity counts the shared cap once; plan, make, sell, return and ledger check for one-way sizes with no container entry; whole-number rules in services, stock and forms). Two older tests used fractional bottles on purpose (a 1.5 return of 3, and 48.4 planned) and were rewritten to whole bottles; one test name and one prefill assertion were added. Each whole-number rule was switched off in turn and a test failed. Full suite 613 tests OK (5 PostgreSQL-only skipped); ruff check and format clean; `makemigrations --check` clean.
- Live test site (https://aquasure.pythonanywhere.com/app/, current live code, real forms, 14 Dec 2026): sizes AQ-1L (1 L) and AQ-1500 (1.5 L) under Aqua Sure Drinking Water, not returnable, minimum stock 200 and 150; Retail, Wholesale and Distributor prices (60/50/45 and 90/80/72) from 1 Dec; raw materials RM-PET1, RM-PET15, RM-CAP28 (one cap for both sizes), RM-LBL1, RM-LBL15; PO-000003 to Chenab (19,870, approved) and GRN-000004 (990 good and 10 rejected 1 L bottles, the rest in full; 19,780 into stock); recipes AQ1L-STD v1 and AQ15L-STD v1 (100 bottles = 100 bottle, 100 cap, 100 label, 1% wastage each), approved; PB-000004 (500 planned, 495 good, 5 bad, material cost 5,807.50, 11.73 each) and PB-000005 (400 planned, 396 good, 4 bad, 5,938.80, 15.00 each); SI-000009 to the walk-in customer: 20 x 60 + 10 x 90 = 2,100 cash, cost 384.62.
- Expected against actual (all match): plan page before any batch 980 / 594 / 2028 bottles; after both plans 387 (28 mm cap runs out first) / 194 / 2028; stock 1 L 475, 1.5 L 386, bottles 485 and 196, cap 391, labels 495 and 196; ledger check "All accounts reconcile" with raw materials 53,867.00, finished goods 19,090.48, payables 34,555.00, receivables 7,520.00; trial balance 576,775.00 = 576,775.00; cash 97,800; revenue 42,220; cost of goods 4,097.52.
- Found on the live site while entering (not fixed, old code): saving is slow (10 to 30 seconds), and moving to another page before the save ends loses the entry: the 1 L Distributor price was lost once and entered again. Checked afterwards: all 6 new prices appear exactly once on Prices, and nothing new was added to Waiting to send. That page still holds the 2 "Needs attention" entries from earlier and one waiting copy of the 7 Dec receipt of 500 for SI-000001 made at 11:59 (the receipt itself was already entered); it was left alone, and the owner can press Remove on it. The new raw materials show "Below minimum" because their minimum (500 and 300) is above what is on hand; that is the reorder signal working.
- The website product list (`apps/website/content.py`) is fixed text, not linked to ERP products; it shows 19 L, 6 L, 1.5 L and 500 ml and has no 1 L. Not changed.
- The whole-number rule, the form fix and the print pages reach the live site with the push of 14 Dec 2026 and the update commands.

## 2026-12-14 — One-page map updated for new sizes, printing and whole bottles

- `AQUA_SURE_One_Page_Map.pdf` (rebuilt by `source/build_one_page_map.py`, still one A4 page, type 7.9 pt): Print order after Approve; the "What you can make now" panel on Plan bottles to make; Mark bottles made takes material out and puts good bottles in; a new group "NAYA RECORD" with a new bottle size (Setup > Products > Edit > Sizes and packaging, then Prices), its material and an approved recipe; and a line that bottle counts are whole numbers. Menu, button and field names checked against the code (recipe approval is needed before a plan: `services.py` uses approved recipes only).
- Not committed or pushed.

## 2026-12-15 — Saving pages is quiet; Refresh now and the PIN moved into the profile menu

- The owner sent a screenshot of the offline app: a dark "Saving pages for offline use… 2 of 44" box in front of the page, and "Refresh now", "Set a PIN" and the saved-pages line loose at the foot of the left menu. Asked for the saving to stay in the background, and for the PIN and Refresh to sit in the profile.
- `static/js/pwa.js`: the progress box is gone; the saving runs without a word. Only a first save on a device ("Ready to work offline."), a save that missed pages and, for a salesman whose load changed, "Your load and delivery pages are saved for offline use." are still said, and the offline and back-online notices are unchanged. The line "Saved pages updated 15 Dec, 11:01" and the Refresh now button show the result.
- The name at the top right is now a profile menu (`<details class="account-menu">`, `templates/app/shell.html`, styles in `app.css`, closing in `static/js/app.js`): saved pages line with Refresh now, the PIN line with Set a PIN or Change PIN and Lock now, Change password, Sign out. On a phone the same lines sit at the foot of the left menu, in the account group, and the loose blocks above it are gone. The two lines are one shared piece (`templates/app/_account_tools.html`) and `pwa.js` and `lock.js` now fill every copy of it.
- Tests: one in `apps/core/tests/test_shell.py` (the lines are in the profile menu and the phone account group, above Change password and Sign out, and nowhere else) and one in `apps/offline/tests/test_offline.py` (no progress message in `pwa.js`; every copy of the line is filled in). README and `docs/offline-design.md` reworded.
- Checked in a browser on a scratch database: the box no longer appears during a refresh; Refresh now updated both copies of the line (no pop-up); Set a PIN closed the menu and opened the PIN panel, Cancel returned to the page; a click elsewhere closed the menu; at 375 px the phone menu shows the name, saved pages with Refresh now, the PIN line, Change password and Sign out.

## 2026-12-15 — A calmer, more grown-up look for the ERP screens

- Request: apply the frontend-design plugin's rules to the ERP and make it look mature. The brand rules in `CLAUDE.md` stayed fixed (colours, Manrope and Inter, dark blue only on the website hero and footer); only how they are used changed. The public website was not touched. The sign-in page keeps its dark-blue left panel, but its boxes and button now follow the same flat style as the rest of the ERP, because the sign-in page shares the ERP's `body.app` styles.
- Cut, because it was decoration and said nothing: the water-wave header and sidebar foot, the page background gradients, the droplet before every section heading and in the Home banner, the glow and lift on cards and buttons, the gradient text on figures, the top accent line on dashboard cards, the translucent filter panel, ALL-CAPS tracked labels (menu groups, table headers, the date above Home).
- Kept or added, because it says something: one hairline edge for every sheet; a rule beside each open menu group showing which links belong to it; the current page marked by a bar and a pale fill; message boxes with a coloured left edge, so colour is not the only signal; status tags with a dot; digits of equal width everywhere (`font-variant-numeric: tabular-nums`) so figures line up in columns; a radius scale (sheets 8 px, controls 6 px, tags 4 px) set once in `body.app` instead of one value for everything; boxes and buttons 40 px tall (were 48).
- Page header is now the title on the page over a hairline, not a card. Quick actions are ordinary buttons with an icon, in one row. Section headings are plain text.
- All in `static/css/app.css` (the "Water theme" block became the "Look" block, plus small changes to the base rules for menu labels, table headers and tags). No template or script changed, so the tests are unaffected. Checked in a browser on a scratch database: Home, a list, a form, a record page, the plan page and the phone view at 375 px.
- The main button goes a shade darker Aqua on hover (not Deep Ocean); quick actions keep Aqua text, as chosen earlier for Home.
- Not done: the PDFs that carry screenshots (the demo guide) still show the old look; they are rebuilt only when asked.

## 2026-12-15 — Left menu is a flat list of sections; the pages of the open section are tabs in the top bar

- Request: the owner showed another app where the left menu has no folding arrows; clicking a section puts its pages as tabs along the top. The ERP now works the same way.
- One list, `apps/core/menu.py` (sections, their pages, the permission and `nav_key` of each), feeds three things: the left menu, the top-bar tabs and the list of pages to save for offline use. `shell.html` no longer repeats every link and permission check by hand (about 100 lines gone); the template tag `app_menu` (replaces the `one_of` filter) hands the result to the template.
- Left menu: Home, Waiting to send, Buying, Making, Stock, Selling, Delivery, Expenses and salary, Profit and production, Reports, Setup, For accountant, Other. A section links to the first page this user may open in it. A section with no page for this user is hidden; one with a single page is that page and shows no tabs. The section the page is in is marked (`aria-current="true"`; the exact page is `"page"`).
- Top bar: the section's name, then one tab per page, the open page underlined; the profile stays on the right. A long row (Setup, For accountant) scrolls sideways, fades where tabs are hidden, scrolls to the open tab on load, and moves with the mouse wheel. The way back and the related links (for example "← Sales") sit in a row under the bar, as before in the top bar. On a phone the menu button is on top, the tabs scroll under it, and the drawer is the flat list.
- Offline: the old code saved every link in the sidebar; with only sections there, that would have saved a handful of pages. The menu now carries `data-menu-pages` (every page the user may open) and `pwa.js` reads it. The worker version and the saved-pages key went to v5, so devices save the pages again once after this update.
- The one-page map (`source/build_one_page_map.py`) now says to pick the page from the tab on top (step 2, the column heading "Kahan se (left menu > tab)" and "Left menu aur tabs"); rebuilt, still one A4 page. The demo guide PDF still shows the old folding menu and is rebuilt only when asked.
- Tests: the group tests became section and tab tests (`test_shell.py`, new `test_menu.py` for the list and its permission, key and namespace rules); the navigation tests now check that every page of the list opens with its own name as the heading and shows itself as the one open tab; a test pins that the offline list and cache version match.
- Checked in a browser on a scratch database: Home, the Sales list, a sale's page (back link and tabs together), Setup (eight tabs, scrolling), a lookup page (Units, which stays under Setup), For accountant (long row, fade, wheel scroll) and the phone view with its drawer. Not checked in a browser: a user with fewer permissions (covered by the menu tests instead).

## 2026-12-15 — After the first look on the test site: no false "server cannot be reached", no admin link, Install app

- The owner sent two screenshots from the test site: the Django admin page (reached by "Users and settings"), and the Waiting to send page with the notice "The server cannot be reached. This is the copy saved on this device…" at the bottom, on a day the server was up. They had asked before that this notice should not come.
- Why the notice came: with a saved copy at hand, the worker gave up on the server after 6 seconds and showed the copy. The free test server needs 10 to 15 seconds for a page, most of all right after a Reload, so the copy came instead of the real page. `SLOW_SERVER_MS` is now 20 seconds (`serviceworker.js`; the page script's own limits were already longer). A device with no connection still fails at once and still gets the saved copy with the notice, because there the notice is true.
- "Users and settings" is no longer in the menu; nothing in the app links to the Django admin now. "Other" had only Website messages left, so that line is now a top-level section called Website messages. Users are still added at the admin address. Not changed: the demo guide and the test guide PDFs still say "Other > Users and settings" (rebuilt only when asked, or when a Users screen inside the app replaces the admin site).
- "Waiting to send" is hidden in the left menu until this device holds a waiting entry (or its page is open); it shows with its number as before.
- New "Install app" button in the profile menu (and the phone menu): shown only when the browser offers installing, and on an iPhone a line saying Share, then Add to Home Screen. The README says there is no store; the app is installed from the browser.
- Tests: the slow-server limit, the install event and button, the Waiting to send line, no link to the admin address in the menu or on Home.

## 2026-12-15 — "What you can make now" shows its figures; Stock is two pages (bottles, material)

- Request: the owner asked what "Runs out first" means and where the bottle count comes from, then asked for a details line, and for the finished bottles and the raw material to be two separate stock pages.
- Plan bottles to make (`production/capacity.py`, `templates/production/batch_form.html`): under "Runs out first" a small line gives the figures of that material, for example "396 pc free, 1.02 pc for each bottle". A recipe with more than one material also has "All materials for ..." that opens a list, one line per material: free ÷ for each bottle = bottles, the one that runs out first at the top. Free is what is in the godown less what saved plans use; for each bottle includes the wastage. Numbers drop trailing zeros (`plain_number`). Still five queries, whatever the size.
- Stock is now two pages with the same columns (Item, Godown, On hand, Average cost, Value, Status; the Type column and Item type filter are gone), and two separate menu sections because the owner found tabs side by side confusing, in the owner's own words: **Stock** is the raw material (page **Material stock**, `/app/inventory/stock/materials/`, `inventory:material_stock_list`, key `material_stock`; Stock in and out stays in this section) and **Inventory** is the made bottles (page **Bottle inventory**, `/app/inventory/stock/bottles/`, `inventory:bottle_stock_list`, key `bottle_stock`; one page, so no tabs). `StockBalanceListView` is now the shared base in `inventory/stock_views.py`. The old `/app/inventory/stock/` redirects to the bottles page and keeps its query. `inventory:balance_list` no longer exists. Adjust stock is on both pages; the adjust form and the back link of Stock in and out point to Material stock. Home's "See all stock" became two links (bottle inventory, material stock).
- Tests: new ones in `test_capacity.py` and `test_stock_list.py`; the existing tests that named `inventory:balance_list` or "Stock in godown" were renamed. 644 tests pass on SQLite; `ruff check` and `ruff format --check` clean.
- Checked in a browser on a scratch database (port 8010): the details line and the open list; both stock pages with their tabs; the left menu with Stock and Inventory as two sections, and the old address redirecting with `?level=in_stock` kept.
- Not done: the PDFs and `source/build_*.py` text still say "Stock > Stock in godown" (one-page map, demo guide, test guide); rebuilt only when asked. Not committed or pushed. The working copy also holds another session's uncommitted changes (menu, offline, profile menu), so a commit of this work must stage only its own hunks.

## 2026-12-15 — Setup > Users: the owner adds people inside the app

- Why: taking "Users and settings" out of the menu left no way to add a salesman's sign-in except by typing the Django admin address. The owner said yes to a Users screen in the app.
- New pages under Setup (all need the owner's `accounts.view_user`, `add_user`, `change_user`): the list (`/app/users/`: username, name, roles, linked employee, can sign in, last signed in; search; a Show filter, default "Can sign in"), New user, Edit user, and Set a new password. Code: `apps/accounts/forms.py`, `apps/accounts/user_views.py`, `templates/accounts/user_form.html`. No migration.
- Rules built in: a person has one or more roles (tick boxes; only the roles in `roles.py`; a group added on the admin site is left alone); no staff or superuser flag and no single permissions are ever set here; the setup account (a superuser, listed as "Full access (setup account)") is shown but not changed here; you cannot change your own roles or turn off your own sign-in, and your own password is changed with Change password in the profile menu (a password set here signs the person out everywhere); usernames and emails are unique ignoring capitals; passwords go through the normal checks (10 characters, not common, not like the name). People are turned off, never deleted.
- Never kept on a device: the three forms are in `ONLINE_ONLY_URL_NAMES` (`apps/offline/rules.py`), so a typed password cannot wait in the device's queue, and the new-user form is not saved ahead of time.
- Activity log: adding a person writes their roles; an edit writes before and after for each field and the roles; a new password writes only that it was set, by whom. No password or hash is ever written.
- Found while checking in the browser: the edit page showed the edited person's name in the top-right profile menu, because the page's object was called `user`. The views now call it `account`, with a test.
- Small things: the "Show password" box now lines up in the form grid (it is wrapped like the other tick boxes); a tick-box list has its own markup and style (`field-choices`).
- Guides: the test guide step G2 and the demo guide line now say Setup > Users (PDFs rebuilt). `docs/plain-wording.md` has the new words (Role, Can sign in, Set a new password); `docs/uat-checklist.md` step 0 points to Setup > Users. The demo and test guides still carry other old menu wording (Stock in godown, etc.).
- Tests: 679 pass (5 PostgreSQL-only skipped); `ruff check` and `ruff format --check` clean; `makemigrations --check` no changes. Checked in a browser on a scratch database: the list, adding a person (a mismatch error first, then saved), the edit page, the password page, and the list and form at 375 px.
- Deploy: no migration and no new setting. After `git pull`, run collectstatic (the CSS changed) and Reload; the existing update one-liner covers it.

## 2026-12-15 — Address boxes offer saved addresses and still take anything typed

- Request: for a new customer or supplier, or a supplier whose address changed, the address should be searchable and typeable both.
- Customer form (each delivery address row): the address, area and city boxes now offer the ones already saved, most used first, as the person types; the supplier form does the same for its address. Anything else can be typed and is saved as typed, and shows up in the list next time. Under the box: "Type it, or start typing to pick one already saved." Nothing is checked against the list.
- How: `apps/core/suggestions.py` (`most_used`, `suggest_from`); `RecordFormMixin.suggestions()` returns the lists (id to values, at most 200 each), `masterdata/form.html` prints each once as a `<datalist>`, so the row that "Add another address" copies uses the same list. The browser does the matching, so it works offline from the saved page. Customers offer customer addresses and suppliers offer supplier addresses; the apps do not read each other's tables.
- Also: the customer list now finds a customer by a word of the street address, and the supplier list finds a supplier by a word of its address (before, customers were found by area and city only and suppliers not by address).
- Tests: `core/tests/test_suggestions.py`, `AddressSuggestionTests` (customers), `SupplierAddressTests` (suppliers). 691 tests pass on SQLite; ruff clean. Checked in a browser on a scratch database: each box is tied to its list with the saved values, a typed new area is kept, the added row uses the same list, the supplier box shows its note.
- Not done: a search of real streets on a map (an online place search such as Google Places or OpenStreetMap). It needs the internet, a service chosen by the owner and, for Google, an account and key; it also sends the typed address to that service. Not committed or pushed.

## 2026-12-15 — Bottles reach inventory only from Bottles made

- Request (the owner, in words): raw material is bought and sits in stock; when making is complete, the good bottles must go straight into inventory (ready bottles for sale); nobody should add stock to inventory by hand; confirming the quantity made should be all that is needed.
- Already true before this change: saving Mark bottles made posts the material out and the good bottles in, in one step (`production/services.py` `complete_batch`). What was wrong: Adjust stock offered "Add to stock" for a bottle size, on the Bottle inventory page too, and the page and message said "stock" where the owner means inventory.
- Changed: (1) Adjust stock refuses "Add to stock" for a bottle size with a plain message (`BOTTLES_COME_FROM_PRODUCTION`); removing broken or lost bottles still works, and materials can still be added; the Bottle inventory page says where bottles come from and its button is now "Remove bottles". The rule is in the form, not in `post_adjustment`, so tests and scripts that seed bottle stock through the service keep working. (2) Good and Bad bottles are optional on Mark bottles made: with both empty all are good; with one filled the other is the rest; more than made in either is refused; a wrong entry in either box (negative, decimal, text) shows its own message. (3) The batch page shows "Added to inventory: N bottles in <godown>". (4) Words: "Good bottles (go to inventory)", "Bad bottles (kept out of inventory)", "Bottles saved and added to inventory (PB-...)"; `docs/plain-wording.md`, the test guide and the demo guide (PDFs rebuilt) follow.
- Tests: 703 pass (5 PostgreSQL-only skipped); ruff and format clean; no migration. Found by review before pushing: a wrong entry in Bad bottles gave a server error (fixed, with tests). New: `inventory/tests/test_bottles_only_from_production.py` and four tests in `production/tests/test_production_views.py`. Checked in a browser on a scratch database: the Bottle inventory page, the Mark bottles made page, and one save with every box left empty (200 bottles added to the main godown).
- Decided by the owner ("Block fully"): no bottles by hand at all, opening stock included. See findings.md.
- Deploy: no migration and no new setting; the existing update one-liner is enough (no CSS or script change, so collectstatic changes nothing).

## 2026-12-15 — Stock and Inventory each get their own adjust form

- Why: the owner opened Stock > Adjust stock and saw "Products" (ready bottles) in the Item list. Stock is material, Inventory is ready bottles, so each page now has its own form.
- Stock > Adjust stock (`/app/inventory/adjustments/new/`): materials only, add or remove, as before. Inventory > Remove bottles (`/app/inventory/adjustments/bottles/new/`, route `inventory:bottle_removal_create`): bottle sizes only, whole numbers, no direction, no cost and no "Opening stock" reason, so it can only take bottles out (a posted "direction=in" is ignored). A bottle posted to the Stock form, or a material to the bottle form, is refused with a plain message. Same permission (`inventory.add_stockmovement`); both are offline-queue forms like before.
- Code: `stock_forms.py` (`kind` = materials or bottles), `stock_views.py` (`BottleRemovalCreateView`), `urls.py`. No migration. Tests: `test_bottles_only_from_production.py` rewritten for the two forms; `test_stock_list.py` and `test_master_data_access.py` cover the new link and permission.
- Checked in a browser on a scratch database: the Stock form's Item list shows materials only; the Remove bottles form shows only Item and Quantity per row, with Inventory highlighted in the menu. The full suite passes (the count includes another session's unfinished expenses tests).

## 2026-12-15 — A type of expense that is not in the list can be typed on the expense form

- Request (owner, with a screenshot of Record expense): if an expense is of another kind than the ones in the list, nothing should be fixed in the program.
- What was found: the types were never fixed in code. They are rows (`ExpenseCategory`), added on a separate page that was only linked from the Expenses list, under the name "Categories", and a new row asks for an account of the chart of accounts, which the owner does not know. So from the expense form there was no sign of any way to add a type.
- Now: under "Type of expense" there is a box "Or type a new type of expense". Choose from the list, or type a name. A name that is new is added when the expense is saved (code EXT-000001 and on, counted under account 6900 Other expenses, active, not for route cash) and the page says so; a name that already exists (any letter case) is reused; one that is switched off is refused. Both filled, or neither, is refused. Nothing is added if the rest of the form is wrong. The addition is written to the activity log. Someone who may not add types sees only the list.
- The accountant moves the type to a better account under Expenses > Types of expense before approving; earlier approved entries are not changed. A new type cannot be paid from route cash until the accountant allows it there.
- Words: "Categories" is now "Types of expense" (page title, link, add button "New type of expense", the list column and the expense page).
- `snapshot()` in `core/crud.py` now skips a form box that is not a field of the record (this box); without it editing a draft failed.
- Tests: `NewExpenseTypeTests` (13). 719 pass (5 PostgreSQL-only skipped); ruff clean. Checked in a browser on a scratch database: typed "Bank charges", saved, the page said it was added under 6900 Other expenses, the type shows in the list next time. No migration, no new setting. Not committed or pushed.

## 2026-12-15 — Every dropdown has a way to add what is missing (shared helper, categories, "add a new" links)

- Request (owner): the same dead end can be elsewhere (customer, supplier, address, ...); look everywhere and make it flexible.
- Audit: the fixed lists in code are of two kinds. Those the books and stock depend on (statuses, account types, payment mode and method, godown type, price type, sales channel, return condition, adjustment and shortfall reasons, pay component type, unit type) stay fixed, because a new value there would break ledger posting or stock routing. The rest are labels only: customer type, vehicle type, packaging type. Everything else was already data (rows) but gave no sign of how to add one.
- Shared helper `NewChoiceMixin` / `NewChoice` in `core/forms.py`: a dropdown of simple records (a name and an active flag) gets a box "Or type a new <noun>" right after it. One or the other; an existing name in any letter case is reused; a switched-off one is refused; the row is made on save, in the same transaction, only if the person may add that record; the activity log and a message say so. Used for the raw material category and the product category. (The expense type, written earlier with its own code, is left as it is; moving it onto this helper is a separate change.)
- "Add a new ..." links: `add_links` on a record view (field -> add page and text). The link shows only to someone who may add that record and goes to the add page with `?next=`; after saving, the person comes back to the form with the new record chosen (`RecordCreateView.get_success_url` / `get_initial`; a `next` that is not on this site is ignored). On: customer in the sales order and in a price, supplier in a purchase order, unit in a raw material, employee in a vehicle and as a customer's salesman.
- Addresses: the customer order form has a box "Or type a new delivery address" after the Delivery address dropdown. A typed address is saved for the chosen customer (label "Delivery", not the default), written to the activity log, and offered from then on; the customer's own saved address with the same words (any letter case) is reused; choosing one and typing one is refused. Only someone who may add customer addresses sees the box. The godown form's address box offers the godown addresses already saved (customers and suppliers were done earlier).
- Coming back: the add link's return fills the box on create and on edit pages, and only the boxes that have an add link are filled from the address.
- Not done on purpose: a link or box inside the rows of a table (items of an order, sizes of a product), and the money forms that choose a customer or supplier on their own page; they still use the pages under Setup. Following an "Add a new ..." link leaves the form without saving it, so what was typed on it has to be typed again; the new record is chosen on the way back.
- Tests: `core/tests/test_new_choice.py` (17), `sales/tests/test_order_address.py` (7), one godown test. No migration for this part.

## 2026-12-15 — Customer type, vehicle type and packaging type are names that can be typed

- The three fixed label lists become a text box that offers the usual names and the ones already used, and keeps whatever is typed (spelling is made to match an earlier one that differs only by letter case or spacing). `core/forms.py` `OpenListMixin`, `core/suggestions.py` `standard_and_used`; the lists are printed once per page like the address lists.
- Migrations `customers.0003`, `delivery.0002`, `catalog.0004`: the field loses its fixed choices (text up to 60 letters), the check `customers_type_valid` is dropped, and the old keys (`walk_in`, `loader_rickshaw`, `dispenser_bottle` ...) are rewritten as their names; going back writes the keys again (anything unknown as "other"). The customer list's Type filter is built from the types in use plus the usual ones.
- Why not tables with their own pages: nothing in the code depends on these three values, so a text box is the smaller change. If the owner later wants to rename a type everywhere at once, they can become tables.
- Tests: `core/tests/test_open_list.py` (8, with the data step both ways). 752 tests pass in all (5 PostgreSQL-only skipped); ruff clean; `makemigrations --check` clean. Checked in a browser on a scratch database: order form -> Add a new customer (typed type "Water shop") -> back on the order with the customer chosen; the raw material form (category box, Add a new unit); the product form (category box, packaging list in the size rows and in the copied row); the vehicle form.
- Deploy: needs `migrate` (the usual one-line update has it). Not committed or pushed.

## 2026-12-15 — Record expense form: fewer boxes

- Request (the owner, from a screenshot of the live form): it carries extra information. The owner chose: take off "Paid to", and show "Paid from" and "Salesman load" only when needed. (The owner also asked to type a type of expense or pick one from the list; another session built that as the box "Or type a new type of expense" under the list.)
- Done: "Paid to" is off the form (the `payee` column stays; an older expense that has one still shows it on its page, and the list search still looks in it). "Paid from (cash or bank)" shows only while "How it was paid" is Paid now, and "Salesman load" only for Paid from a salesman's route cash. It is a general rule: a form box can set `show_when = "<field>:<value>"`, `_form_field.html` writes it as `data-show-when`, and `app.js` shows or hides the box. Without the script every box shows and the server ignores the one that does not apply.
- Tests: `expenses/tests/test_form_fields.py`; `test_form_labels.py` no longer lists Paid to. The full suite passes (756, 5 PostgreSQL-only skipped); ruff clean; no migration. Checked in a browser on a scratch database: Paid now shows Paid from only, To be paid later shows neither, route cash shows Salesman load only.
- Deploy: `app.js` changed, so the update needs collectstatic (it is in the usual line) and Ctrl+F5.
- Found by review: the journal line of an approved expense took its text from the payee, so with no "Paid to" it would be empty; it now falls back to "What it was for" (`accounting/posting.py`, tested; entries already posted are unchanged). The test guide and the demo guide no longer list Paid to (PDFs rebuilt); the demo guide's screenshot of the form is still the old one.
- Not done: the other boxes ("How it was paid", "Bill or receipt number") stay; the owner asked what "What it was for" means (answered: a short note of the actual spending, such as diesel for the van; the type is the group).

## 2026-12-15 — Users: extra access for one person (view only, add, edit)

- Request (owner): can several users be made, with access per person, so one may only look, another add, another edit or delete?
- Answer: several users were already possible (Setup > Users, with the ten roles; Auditor / Read-only is a look-only role). New: under Roles, a table "Extra access" with 19 areas; per area No extra access, View only, View and add new, or View, add and edit. See findings.md for the decisions (kept as the person's own permissions, no migration; no delete level because nothing is ever deleted; money, approval and setup actions stay with roles).
- Code: `ACCESS_AREAS` and `Area` in `accounts/roles.py`; new `accounts/access.py` (read levels, save levels, text); the Users forms add one drop-down per area (`accounts/forms.py`) and the form draws them as a table (`accounts/_access_table.html`, a `form_fields` block in `masterdata/form.html`, CSS in `app.css`); the Users list has an "Extra access" column and the activity log has "extra access".
- Tests: `accounts/tests/test_access.py` (map checks: every name is a real permission, no delete, nothing that stays with roles, no permission in two areas, levels include the ones before; what each level opens and refuses on the real customer pages; keeping, lowering, other permissions kept, `sync_roles` leaves it; the forms, the log, the own-account lock, the query count of the list). One older test changed (the message when nothing is chosen; the log now has "extra access"). 794 tests pass (5 PostgreSQL-only skipped); ruff and format clean; `makemigrations --check` clean.
- Checked in a browser on a scratch database: made a person with no role, Customers View only and Suppliers View, add and edit; signed in as them: Setup shows Customers (no New, no Edit) and Suppliers (New, Edit); /app/users/ is refused (403).
- Found in that check and fixed: Home told this person "Your account has no work areas yet" because it only looked at the figures it can draw, not at the menu (the same happened to any role whose pages hold no figures). `core/menu.py` `has_work_pages`; the dashboard test covers it. The refused page (403) now says "the right role or access". No other place decides from role membership: the only uses of groups are the Users screen itself.
- Deploy: no migration, no new setting; `app.css` changed, so the update needs collectstatic (in the usual line) and Ctrl+F5. Not committed or pushed.

## 2026-12-17 — Order to delivery: fewer steps

- Request (owner, a layman reading the sales workflow): the order-to-delivery path has too many steps. The owner chose to shorten that path first. The steps listed were: save the order, Confirm, make a load, Issue stock, Add pre-booked order on the load, Accept, deliver, Check in, Settle cash.
- Done (two changes, each its own commit):
  1. A new customer order is confirmed as it is saved (`OrderCreateView.after_save` calls `confirm_order`, so prices, the audit entry and the confirmer are the same as before). A confirmed order can be edited until it is on a load (`SalesOrder.is_editable`: Draft, or Confirmed with no delivery that is not cancelled). Someone who has Add but not Change on orders leaves the order as Draft; Confirm order stays for old drafts and for that case.
  2. "Put on a load" on an open order: a page that asks for the salesman load (`route_sales:order_put_on_load`, `PutOrderOnLoadView`, `PutOnLoadForm`) and runs the same `plan_order_drop` as the old "Add pre-booked order" on the load, which stays. The button needs the permission to change loads and shows only while the order is open and not already planned.
- Tests: sales order tests changed (create confirms; edit while confirmed; add-only person gets a draft; locked once on a load), three route tests added. The full suite passes (798, 5 PostgreSQL-only skipped); ruff clean; no migration.
- Not done (still in the list from the owner's question): Check in and Settle cash as one End of day screen; Accept load; Return credit applying itself; the one Sales home page with three buttons; "Post ..." button wording and the Channel box. Not checked in a browser. Not pushed.
- Deploy: no migration, no new setting, no static file changed; the usual update line.

## 2026-12-17 — The rest of the shorter sales path

- Request (owner): do the five items left from the order-to-delivery list. One commit each.
- Wording: delivery, return and check-in screens say Save, not Post; "drop" reads "delivery" in messages. Accountant screens keep their words.
- Channel: not asked on an order or shown on order and sale pages; an order with a salesman is a salesman order (`SalesOrderForm.clean`). The column stays in the database and the Sales report can still group by it.
- Return credit: it already went to the returned sale by itself. Now what is left over also goes to the customer's oldest unpaid sales (`post_return` uses `oldest_first_plan`); any rest stays as credit.
- Accept load: no longer needed as a step. The salesman's own first delivery accepts the load (`SalesmanLoad.takes_deliveries_from`, `post_drop`); the button stays, as "Accept load". Anyone else still cannot deliver on an issued load, so FR-066 still rests on the salesman's own action. Pages of an issued load are saved to the salesman's phone too.
- End of day: one screen (`route_sales:end_of_day`) for someone who may both check in and settle (the owner). Both save or neither. Storekeeper and accountant keep their separate screens. Online only.
- Start selling: first page of Selling for a person who may make a sale (`sales:home`), with Sell now, Book an order, Today's route.
- Tests: 803 pass (5 PostgreSQL-only skipped); ruff clean; no migration. Not checked in a browser. Not pushed.
- Guides: test guide, demo guide and one-page map updated and rebuilt; demo guide screenshots are older than these screens.
- Deploy: no migration, no new setting, no static file changed; the usual update line.

## 2026-12-17 — Data entry and reports: fewer clicks

- Request (owner): after sales, fix the data entry and reports workflow the same way.
- Done, one commit each: "Pay supplier" on a stock receipt with the supplier chosen; "Save and approve" on expenses and orders to suppliers; "Save and add another" on new-record forms; Today / Yesterday / This month / Last month above dated reports; report list says what each report tells, and report words are plain.
- Tests: 812 pass (5 PostgreSQL-only skipped); ruff clean; no migration. Not checked in a browser. Not pushed.
- Guides not updated: the old steps in them still work.
- Deploy: no migration, no new setting; `app.css` changed, so collectstatic (in the usual line) and Ctrl+F5.


## 2026-12-17 — Empty bottles section, shorter sale screen, three Selling tabs

- Request (owner): too many Selling tabs for a simple sale; a separate section for 19 L bottles coming back, received against the sale they went out on, with full history; name and phone when a walk-in takes a bottle away.
- Done, one commit each: the Empty bottles section; the walk-in rule; the shorter sale screen; Receive empties on a saved sale; Selling as Sell / Bills and orders / Customer accounts.
- Checked in a browser on a copy of the local database with sample data (walk-in refused, walk-in named, receive one of two, pending list, wholesale on credit). Not pushed.
- Guides not updated: their Selling tabs and New sale steps are older than these screens.
- Deploy: one migration (containers 0003) and new role permissions, so `migrate` and `sync_roles` (both in the usual line); collectstatic and Ctrl+F5.

## 2026-12-17 — Date choices everywhere

- Added 1 day, 7 days, 30 days, This month, Last month and Custom (From/To) to reports, dated lists, activity log, website messages, pending bottles, accounting reports, Profit and production and Home. No migration; static files changed. Not pushed.

## 2026-12-17 — Buying: fewer steps

- Request (owner): place the order, receive it right there when it arrives, and keep the whole history in one more tab.
- Done, one commit each: ordered quantity filled in on the receive screen (good plus rejected may not exceed it); Receive button on approved rows of Order material; History tab with "Arrived on" (Order material keeps open orders only); **Place order** saves and approves in one press.
- Approval stays (SRS 6.1): an order entered by someone who may not approve is a draft until approved.
- Added "Close order, the rest will not come" (with a reason) for a part-received order.
- Guides and one-page map updated and rebuilt; demo guide screenshots are older than these screens.
- Deploy: one migration (purchases 0003, in the usual `migrate`), no new setting; `app.css` changed, so collectstatic (in the usual line) and Ctrl+F5.

## 2026-12-17 — Ready bottles and tidier date filters

- Request (owner): the bottle inventory page made no sense; later, the date filter bar looked messy.
- Done, one commit each: Make bottles button on the bottle page; a plain line on why the number goes up and down; Remove bottles without a plus; "Inventory" renamed to Ready bottles; From and To hidden until Custom; pending bottles filters apply by themselves.
- Open: no way to enter bottles filled before the system was in use (offered an owner-only entry).
- Deploy: `app.js` changed, so collectstatic and Ctrl+F5; no new migration beyond purchases 0003.


## 2026-12-17 — Inventory: add bottles by hand

- Request (owner): call the section Inventory, and allow bottles to be added by hand as well as from Making.
- Done, one commit each: name back to Inventory; **Add bottles** page (two reasons, cost per bottle required, main godown chosen at the start); docs and demo guide.
- Checked: full suite, ruff, and an add in the browser on a scratch database followed by `check_ledger`.
- Deploy: no migration, setting or static file change.

## 2026-12-17 — Profit and production: no Month list

- Request (owner): This month, Last month, the Month list and Custom did the same work.
- Done: the Month list is removed; the date buttons stay, older months go through Custom. `?month=` in an old link now shows this month.
- Deploy: no migration, setting or static file change.

## 2026-12-18 — Products page made plainer

- Request (owner): rate the product setup; then do the three fixes offered.
- Done, one commit each: Convert units and Returnable bottles names; one More button for the four setup links; sizes and today's retail rate in the products list.
- Not done: SKU and Packaging type on the product form keep their names.
- Deploy: `app.css` changed, so collectstatic (in the usual line) and Ctrl+F5; no migration.

## 2026-12-18 — Suppliers can have several contacts

- Request (owner): one supplier (SES Group) has several people to call.
- Done: new SupplierContact (name, role, phone, email) shown as "More contacts" on the supplier page; list search finds them; Owner and Purchasing roles manage them like suppliers.
- Deploy: one migration (suppliers 0002), so the usual update line (it runs migrate); no static file or setting change.

## 2026-12-29 — Material quantities in pieces or kg

- Request (owner): quantities can be typed by weight (for example 1 kg of caps) as well as by count.
- Done: a material can store the weight of one piece (grams). Where a material quantity is typed (purchase order line, receive goods, recipe line, batch "used", stock adjustment) there is a Pieces / Kg drop-down. Kg is turned into whole pieces (half up) before saving; stock, cost and ledgers stay in pieces. Kg is refused for a material without a piece weight.
- Price and unit cost stay per piece (help text says so).
- Deploy: one migration (materials 0002) and `app.css` changed, so the usual update line plus collectstatic and Ctrl+F5.

## 2026-12-30 — One-page flows, step 1: Buying

- Request (owner): make each module's flow easy, one by one (1 Buying, 2 Selling, 3 Making, 4 Empty bottles, 5 Delivery, 6 Stock, 7 Expenses and salary).
- Done (1): the order page now has a steps bar (Write the order, Approve, Receive material, Pay supplier), one "Next:" line, what we owe the supplier, and a Pay supplier button (needs the payment permission). The bar is generic (`flow_steps` / `next_step` on `DocumentDetailView`) so Selling and Making reuse it.
- Deploy: `app.css` changed, so collectstatic and Ctrl+F5; no migration.

## 2026-12-30 — One-page flows, step 2: Selling

- Done (2): the sale page has a steps bar (Sale saved, Money received, Empty bottles back when bottles were given and the person may take empties) and a "Next:" line with what the customer owes and how many empties are still out. The order page has Write the order, Confirm, Deliver, Money received. The customer balance page has a "Next:" line (owes, in credit, or nothing owed); it already had Money received.
- The "Next:" line now also shows on pages that have no steps (`detail.html`).
- Deploy: no migration; `detail.html` and `app.css` changed (from step 1 too), so collectstatic and Ctrl+F5.

## 2026-12-30 — One-page flows, step 3: Making

- Done (3): the batch page has a steps bar (Plan the batch, Make the bottles, Bottles in inventory) and a "Next:" line: material short (with an Order material button), material ready, a failed water test, or how many good bottles went to inventory. The recipe page has Write the recipe, Approve, Use it to make bottles. Water tests setup is left as it is (setup, not a flow).
- Deploy: no migration, no new static file.

## 2026-12-30 — One-page flows, step 4: Empty bottles

- Done (4): Pending bottles page says how many customers still hold empties, tells the user to press Receive on a line, and shows what each customer holds in all next to each line. The three pages stay as tabs of one section (Pending, With customers, In and out).
- Deploy: no migration, no static file change.

## 2026-12-30 — One-page flows, step 5: Delivery

- Done (5): the load page has a steps bar (Plan the load, Give stock, Deliver, Check in returned stock, Settle cash) and a "Next:" line for each stage; the delivery page says what to do next (save the delivery, or open the sale for money and empties).
- Deploy: no migration, no static file change.

## 2026-12-30 — One-page flows, step 6: Stock

- Done (6): the separate "Inventory" menu section is gone. Stock is now one section with three tabs: Material in godown, Inventory (ready bottles), Stock history. No page, URL or permission changed.
- Deploy: no migration, no static file change.

## 2026-12-30 — One-page flows, step 7: Expenses and salary

- Done (7): the expense page has a steps bar (Write, Approve, Pay) and a "Next:" line; the salary page has Prepare the salary, Approve, Pay; the pay period page tells the user to press Prepare payrolls. In the menu, Salaries, Salary setup, Advances and Commission are one "Staff pay" tab next to Expenses.
- Deploy: no migration, no static file change beyond step 1.

## 2026-12-30 — One page for each job (all seven flows)

- Added a shared hook, `inline_forms()`, on document pages. A form can now be filled in on the page itself and still posts to the screen that does the work. After a save the user comes back to the same page (`next` is checked to be a page of this site).
- 1 Buying: receive stock and pay the supplier on the purchase order page.
- 2 Selling: money received and empty bottles back on the sale page.
- 3 Making: mark bottles made on the batch page.
- 4 Empty bottles: the pending list takes the number of bottles back on each line.
- 5 Delivery: issue stock, end of day / check in, and settle cash on the load page. Recording a delivery stays on its own screen.
- 6 Stock: the adjust form sits under the stock list. "Add bottles" stays a separate screen, because two stock forms on one page would clash.
- 7 Expenses and salary: pay on the expense page and on the salary page.
- The old screens still work. They show the errors when a form is wrong.

## 2026-12-30: Stock and Inventory split, fewer tabs
- Menu: "Stock" is raw material (Material in godown, Stock history); "Inventory" is its own section for made bottles.
- "Bottles with customers" and "Bottles in and out" are now one tab with two sub-pages.
- Home page left as it is: it already shows today's sales, money received, money to collect, profit and stock from the shared functions; extra boxes would only repeat them.
- Test added: the sum of each customer's ledger balance equals the shared receivable total shown on the reports and the home page.
- Universal rule (owner): enter data once; one shared function per money figure.

## 2026-12-31: Website product photos and prices
- Owner's prices on Home and Products: 500 ml Blue Label Rs 20, 500 ml Purple Label Rs 30, 1.5 L Blue Label Rs 35, 1.5 L Purple Label Rs 55. Kept in `apps/website/content.py`, not read from the ERP price list.
- Photos cut out of the owner's pictures to `static/img/products/` (same 280x640 canvas). 6 L and 19 L still use drawings and show no price.
- Waiting on the owner: price and size of the large blue bottles (labels say 5.5 L, site lists 6 L); footage of the plant for a purification video.
- Same day: logo is now the "Aqua Sure" wordmark with the drop on the "a" (`website/_wordmark.html`); product photos straightened; 19 L uses a photo sent by the owner (looks like an internet product photo) with our label added; home hero uses the photos.
- Home hero now shows the 19 L and the two purple-label bottles; the 19 L photo was made clear with a purple cap and the same purple label.
- Same day: 19 L tint softened. The bottle-clip video was removed at the owner's request; AI-made process videos are to be agreed (cost first).
- Videos added with the owner's approval: process video on Our Process, a muted pouring-water loop behind the Home header, a delivery truck loop on Delivery. Looping videos have a pause button and stay still for visitors who prefer less motion.
- Checked: apps.website tests (26) and ruff pass; Home, Our Process and Delivery viewed on desktop and mobile. Not committed yet. Still wanted: the owner's own plant footage (filters, testing).
- Owner sent two reference reels: videos now autoplay and loop with no buttons or controls (visitors who prefer less motion still see a still picture). Process video steps now match the page list, and phones get an upright version. apps.website tests (28) and ruff pass. Not committed.

## 2026-12-31: Company profile PDF
- `docs/AQUA_SURE_Company_Profile.pdf` (15 pages), built by `source/company_profile/build.py`, layout after a sample the owner sent. Not committed.
- Left out until the owner gives them: CEO name and message, founding year, address and email, team, clients, NTN and licences, real plant photos. Welcome message is draft wording.
- Home header is now a full video (upright version for phones) with a navy shade and short text; the bottle picture and rings are gone. Purity, Quality and Trust cards have videos. 6 L bottle removed for now; blue bottles brightened and all bottle photos given a shadow. Company profile PDF moved to docs/. apps.website tests (31) and ruff pass. Not committed.
- Removed the "Representative footage" notes from Home at the owner's request (the Our Process page keeps its note).
- Removed the Team / Staff sign in link from the website footer at the owner's request; staff sign in at /app/login/.
- 2027-01-01: new 19 L photo from the owner on the website, price Rs 150 (website only, not the ERP price list).
- 2027-01-01: new 500 ml and 1.5 L Blue Label photos from the owner; softer shadow under the bottles (no glow).
- 2027-01-01: new Purple Label photos from the owner; taller bottle area on the Home cards so labels read better. The owner has a domain and shared hosting; deployment is next.
- 2027-01-01: hosting will be cPanel-style shared hosting with PostgreSQL: added aquasure/passenger_wsgi.py and README steps. Not yet tried on the host; its PostgreSQL version must be 14 or newer.
- 2027-01-01: CEO message poster (Salman Farooq) in docs/, built by source/ceo_message/build.py. The wording is a draft for the CEO to approve.
- 2027-01-01: the host has only PostgreSQL 13 (this replaces 'must be 14 or newer' above). Added config/postgresql13, used only with DB_POSTGRESQL_13=true in production. Remove it once the host offers 14.
- 2027-01-01: first full run on PostgreSQL (local 18, with the new backend): fixed two append-only triggers that stopped migrate, and expense approval failing on a row lock. 904 of 905 pass; test_balanced_entry_posts_with_a_number_and_monthly_period expects JE-000001, which a database sequence does not give. Not run on a real PostgreSQL 13.
- 2027-01-01: the host does not have btree_gist, so catalog 0002 now falls back to a trigger that rejects overlapping price periods the same way. README check updated.

## 2027-01-01: cPanel deployment live, CEO section

- https://aquasure.pk is live. cPanel had overwritten passenger_wsgi.py (restored on the server, noted in the README).
- Open: videos fail on the host; any Range request under /static/ returns 500 (plain GET is 200). Fix not applied yet.
- Open: no database backup on the host; confirm the superuser password was changed.
- Added the CEO message to the Home page (website tests 33 OK, ruff OK, desktop and mobile checked). Not committed. The wording is a draft for the CEO to confirm.

## 2027-01-01: videos and hero fit

- Cause of the dead videos: LiteSpeed file_wrapper calls fileno() on partial files (io.UnsupportedOperation). config/wsgi.py now drops wsgi.file_wrapper; reproduced before (failed) and after (206). Not yet verified on the host.
- Home hero now fills the first screen (checked 1280x585, 1536x740, 375x667, 360x640).
- 34 tests (core wsgi + website) OK, ruff OK. Not committed.
