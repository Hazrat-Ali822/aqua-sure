# Task Plan — AQUA SURE Website and ERP

## Goal

Build one Django application (`aquasure/`) that serves:

1. **The public website.** A premium brand site following the "Premium Ocean + Crystal Water" direction: Manrope/Inter type and the agreed colour palette.
2. **The ERP.** Built sprint by sprint, following SRS v1.1 section 12.

## Current phase

Sprints 1 to 6 and the website first release are built and verified on SQLite. Two things are waiting:

- a PostgreSQL test run
- the owner's confirmation of the website facts

## Phases

### Phase 0 — Governance and setup (complete)

- [x] Project `CLAUDE.md` holds the engineering standards and the project facts.
- [x] Planning files are in place: `task_plan.md`, `findings.md`, `progress.md`.
- [x] Python virtualenv at `.venv` with pinned dependencies.

### Phase 1 — Sprint 1: ERP foundation (code complete)

- [x] Django project with split settings (`base`, `local`, `production`, `test`) and environment-based secrets.
- [x] Custom user model in the first migration (FR-001), with case-insensitive unique email.
- [x] Authentication:
  - [x] login, logout (POST only) and password change
  - [x] lockout after 5 failures per username and IP pair (django-axes)
- [x] RBAC: the 10 SRS roles as Django groups, synced by `manage.py sync_roles`.
- [x] Audit foundation:
  - [x] append-only `AuditEvent` records (model and queryset guards, plus a PostgreSQL trigger)
  - [x] login, logout, login-failure, password-change and role-sync events
- [x] Dashboard shell with permission-gated tiles and navigation.
- [x] Audit log screen and website enquiries screen.
- [x] Security headers: CSP (no `unsafe-inline`), Permissions-Policy, X-Frame-Options DENY and nosniff.
- [x] Checks pass: 65 tests, ruff, `check --deploy` (two deliberate HSTS warnings only) and the manifest static build.
- [ ] Run the test suite on PostgreSQL. **Blocked:** needs the dev role and database (see `aquasure/README.md`). This also runs the audit trigger test, which is skipped on SQLite.
- [ ] Set up CI to run the tests on every push. The local git repository exists (branch `main`); waiting on a remote.

### Phase 2 — Website first release (code complete)

- [x] Brand design tokens and a responsive layout (checked at desktop width and at 375 px mobile).
- [x] Pages: Home, Products, Our Process, Delivery, Contact, plus the 403, 404 and 500 pages.
- [x] Enquiry form:
  - [x] CSRF protection, honeypot field and per-IP rate limit
  - [x] accessible error messages
  - [x] enquiries stored in the database and visible in the ERP and the admin
- [ ] Replace the SVG illustrations with real photography. **Waiting on the owner.**
- [ ] Owner confirms the business facts listed in `findings.md`.
- [ ] Owner provides the contact details for `.env`.

### Phase 3 — Sprint 2: master data (code complete)

Exit condition from SRS section 12: validated CRUD, unique codes, effective-dated prices.

- [x] Shared CRUD framework (`apps/core/crud.py`):
  - list, add and edit screens with search, filters and pagination
  - server-side view/add/change permissions
  - an atomic save of a form plus its inline rows, with every create and edit audited (before/after values)
  - no delete; records are deactivated instead
- [x] Unique business codes: stored upper-case, so uniqueness is case-insensitive; format is checked.
- [x] `catalog`: units, unit conversions (same unit type only), product categories, products with inline variants (SKU, barcode, capacity, packaging, returnable flag), and effective-dated prices.
  - Overlapping price periods are rejected by validation, and on PostgreSQL also by an exclusion constraint.
  - A price that has already taken effect is locked except its end date.
  - `get_effective_price()` returns the price in effect on a date; a customer-specific price wins.
- [x] `materials`: material categories and raw materials.
- [x] `suppliers`: supplier records with terms and tax number.
- [x] `customers`: customer records with credit limit, terms and assigned salesman, plus delivery addresses (one default per customer).
- [x] `employees`: employee records, with an optional link to a sign-in account.
- [x] `delivery`: vehicles, company-owned or employee-owned (the owner is required for employee-owned).
- [x] `inventory`: warehouses of type main, vehicle or damaged. A vehicle location needs a vehicle, and there is one default warehouse, which must be an active main warehouse.
- [x] Role permissions for master data in `roles.py`. No role has delete permissions.
- [x] Checks pass: 124 tests (2 PostgreSQL-only skipped), ruff, migrations. Checked in the browser preview.
- [ ] Run on PostgreSQL. This covers the price exclusion constraint and the audit trigger tests.
- [ ] Owner decisions: see "Sprint 2 assumptions" in `findings.md`.

### Phase 4 — Sprint 3: purchasing, inventory and production (code complete)

Exit condition from SRS section 12: purchase-to-stock and production-to-stock integration tests pass.

- [x] Stock ledger (`inventory/services.py`), the only code that changes stock:
  - Posted movements and their lines are immutable: the model rejects changes, and on PostgreSQL a trigger also blocks UPDATE and DELETE.
  - Balances are locked in a fixed order while they change, and on-hand stock cannot go negative.
  - Costing is perpetual weighted average. Each balance stores its exact total value, so stock value reconciles to the posted line totals to the paisa.
  - Document numbers are gap-free, and a repeated form submission does not post twice.
  - Stock adjustments can be reversed.
- [x] Purchasing:
  - Purchase orders are created as drafts, with totals calculated on the server; an approved order is locked.
  - Goods receipts can be partial. Accepted quantities enter stock at net cost (excluding tax); rejected goods stay on order.
  - Over-receipt is blocked, and the order status updates automatically.
- [x] Production:
  - Quality parameters, with limits only when the owner sets them.
  - Versioned recipes: an approved recipe is locked, and a newer approved version ends the previous one.
  - Batches are planned on the recipe in effect, with wastage added to planned material use.
  - Completing a batch posts the actual consumption, puts only accepted output into stock at the exact material cost, and records quality checks.
- [x] Screens:
  - stock on hand (with total value and below-minimum filter), stock movements and adjustments
  - purchase orders, goods receipts
  - recipes, batches, quality parameters
- [x] Roles: the Owner approves orders and recipes and adjusts stock. The Storekeeper posts receipts. The Production Supervisor runs recipes and batches.
- [x] Checks pass: 180 tests (4 PostgreSQL-only skipped), ruff, migrations. The full flow was run in the browser preview.
- [ ] Run the tests on PostgreSQL, including the concurrent "last units" test (AT-12) and the trigger tests.
- [ ] Owner and accountant decisions: see "Sprint 3 assumptions" in `findings.md`.

### Phase 5 — Sprint 4: sales and routes (code complete)

Exit condition from SRS section 12: order-to-cash, delivery, container, and load-to-settlement reconciliation tests pass.

- [x] Stock transfers between locations (paired movements at average cost), plus sale, sales-return and shortage movements.
- [x] Container types (catalog) and a price list on each customer.
- [x] `sales`: sales orders, counter sales, invoices and sales returns. Prices come from the price list; each invoice line keeps the cost the goods left at.
- [x] `payments`: customer receipts, allocation to invoices, unapplied credit, the credit-limit check, and customer account screens.
- [x] `containers`: customer container ledger and holdings, with owner adjustments.
- [x] `route_sales`: salesman loads, issue and top-up, salesman acceptance, planned and spot drops, check-in of stock and empties, cash settlement, salesman shortages and waivers.
- [x] Roles and navigation. Tests cover AT-03 to AT-07 and AT-13 to AT-19.
- [x] Checks pass: 241 tests (4 PostgreSQL-only skipped), ruff, migrations. The full route day was run in the browser preview, including the drop form at phone width.
- [ ] Run the tests on PostgreSQL.
- [ ] Owner and accountant decisions: see "Sprint 4 assumptions" in `findings.md`.

### Phase 6 — Sprint 5: commission, payroll, expenses and accounting (code complete)

Exit condition from SRS section 12: balanced postings, payroll controls and financial reconciliation pass.

- [x] `accounting`: chart of accounts (seeded, editable), monthly periods (open, closed, owner-only reopen), immutable double-entry journals with reversal, manual journals, and the posting-rule map.
- [x] Reports: trial balance, profit and loss, balance sheet, account ledger, and ledger reconciliation.
- [x] Journals from earlier documents: goods receipts, production batches, stock adjustments and their reversals, sales invoices, sales returns, customer receipts, load check-in shortages, cash settlement, shortage waivers.
- [x] Supplier payments against accounts payable, with supplier balances.
- [x] `expenses`: categories, draft and approval, paid / payable / paid from a salesman's route cash, and payment of payables. Route expenses reduce the cash expected at settlement (SRS 6.6 example).
- [x] `payroll`: salary components and effective-dated structures, salary advances, monthly periods, payroll preparation, editing, approval and one-time payment, shortage and advance recovery.
- [x] `commission`: plans with rules (percentage, per unit, tiers, product rules, target bonus), salesman assignments, calculation with auditable source lines and return reversals, approval, inclusion in payroll.
- [x] Roles and navigation. Tests cover AT-08 to AT-11, payroll controls and reconciliation of every control account.
- [x] Checks pass on SQLite: the full test suite, ruff and migrations. Browser preview of the reports, expenses, payroll and commission screens, including the payroll form at phone width.
- [ ] Run the tests on PostgreSQL.
- [ ] Owner and accountant decisions: see "Sprint 5 assumptions" in `findings.md`.

### Test deployment (owner testing)

- [x] `config.settings.staging`: production security with SQLite, for PythonAnywhere's free plan.
- [x] Step-by-step guide in `aquasure/README.md` ("Test deployment on PythonAnywhere").
- [ ] The user deploys to PythonAnywhere and checks that the audit log records real client IP addresses.

### Phase 7 — Sprint 6: reports, audit review, security and performance testing, deployment (code complete)

Exit condition from SRS section 12: UAT sign-off, backup restore verified, production checklist complete.

- [x] `reports`: sales and gross margin, receivables ageing, payables ageing, route settlement, stock on vehicles, production, stock movement summary, expenses by category, employee cost. Each report has a CSV download and its own permission.
- [x] Audit review: filters by action, user, record type and date; an event detail page with before and after values; CSV export.
- [x] Security testing:
  - a URL sweep over every ERP page for signed-out users, users without a role, and superusers
  - a scan for unsafe output and raw SQL
  - `check --deploy` on production settings
- [x] Performance testing:
  - about 3,300 invoices and 19,000 journal lines, seeded through the services
  - every main screen measured, one N+1 query fixed
  - a regression test that query counts do not grow with rows
- [x] Deployment files in `aquasure/deploy/`: Gunicorn service, Nginx site, backup script, restore drill script.
- [x] `manage.py check_ledger` for daily and post-restore checks.
- [x] Restore drill on SQLite, including the volume database. The PostgreSQL drill is scripted in `deploy/restore-drill.sh`.
- [x] `docs/uat-checklist.md` and `docs/production-checklist.md`.
- [ ] UAT on PythonAnywhere and sign-off (owner and accountant).
- [ ] PostgreSQL: the test suite and a restore drill on the production server (see the production checklist).
- [ ] Production checklist completed on the real server.

### Phase 8 — Simple dashboard and plain wording (code complete, uncommitted)

Spec: `docs/superpowers/specs/2026-12-02-simple-dashboard-design.md`. Plan: `docs/superpowers/plans/2026-12-02-simple-dashboard.md`. Branch: `feature/simple-dashboard`.

- [x] Dashboard shows the business chain for Today and This month: stock received, bottles made against plan (with material used), sales net of returns, money received; plus money to collect, stock in godown and items needing attention. Each figure follows the permission of its existing report or list.
- [x] Website enquiries, failed sign-ins and the roles panel removed from the dashboard.
- [x] Sidebar regrouped with plain names; accountant screens under "For accountant". Glossary in `docs/plain-wording.md`.
- [x] Page titles, add buttons, headings, back links and report titles match the sidebar names.
- [x] Checks pass on SQLite: 381 tests (5 PostgreSQL-only skipped), ruff, migrations. Browser check at desktop and 375 px.
- [ ] Owner reviews the new dashboard and wording.
- [x] Committed and pushed to `main`.

### Phase 9 — Plain labels on daily forms, account bar at the top (code complete)

Spec: `docs/superpowers/specs/2026-12-05-plain-form-labels-design.md`. Plan: `docs/superpowers/plans/2026-12-05-plain-form-labels.md`.

- [x] Daily forms use plain labels and help text: Order to supplier, Receive stock, Plan bottles to make, Mark bottles made, New sale, Money received (bills), New expense, Salesman load. Glossary updated.
- [x] Name, Change password and Sign out moved from the sidebar foot to a top bar at the top right; the phone drawer makes it inert while open.
- [x] Checks on SQLite: 392 tests (5 PostgreSQL-only skipped), ruff, migrations. Browser check at desktop and 375 px.
- [ ] Follow-up: help text is not announced by screen readers (`aria-describedby` points to an id the templates do not set); project-wide, 3 template lines.
- [ ] Follow-up: list column headers, admin and accountant/Setup forms keep the old field names.

### Phase 10 — Profit and production (code complete)

Spec: `docs/superpowers/specs/2026-12-06-profit-and-production-design.md`. Plan: `docs/superpowers/plans/2026-12-06-profit-and-production.md`.

- [x] Plan form shows "What you can make now" per product (free material = stock less material of planned batches) and warns before planning more ("Plan anyway").
- [x] "Mark bottles made" asks "Why fewer?" (reason + note) when fewer were made, and warns when material use is outside 90–120 % of expected. Migration `production.0002_batch_shortfall`.
- [x] New page "Profit and production" (month picker): money from sales, cost of bottles sold, other costs, profit — same figure as the Profit and loss report; batches with reasons; bottles sold per product with a reconciling line. Dashboard card "Profit this month".
- [x] Plain words on batch, receipt and sale pages and messages; 2-decimal display.
- [x] Checks on SQLite: 447 tests (5 PostgreSQL-only skipped), ruff, migrations. Browser walk-through on the local database.
- [x] Wording pass: "1 bottle" singular; PKR on "Cost each"; receipt detail Godown/Good/Cost each; "Should use" on the completion form; "Plan … cancelled" / "Cancel plan"; note under rounded cost tables.
- [x] "Plan anyway" shown only with the capacity warning; `complete_batch` refuses a note over 255 characters.
- [ ] Follow-up: receipt status "Posted", "Purchase order" and "Stock movement" labels on the receipt page.

## Errors log

| Date | Error | Resolution |
| --- | --- | --- |
| 2026-11-30 | `psql` against local PostgreSQL 18: `fe_sendauth: no password supplied` | Tests run on SQLite until the user creates a dev role and database. |
| 2026-11-30 | Bash heredoc for the settings files failed (`unexpected EOF`) | Wrote those files with the editor tool instead. |
| 2026-11-30 | Font URL test expected `&amp;` | Templates keep a raw `&` in the href, which is valid HTML5. The test was fixed. |

### Phase 11 — Screen review and water theme (code complete)

Review: `AQUA_SURE_UI_Review.pdf` (`source/build_ui_review.py`).

- [x] Plain wording on list pages, columns, buttons, empty messages; "New …" button rule.
- [x] One date format (8 Dec 2026).
- [x] Forms: "Choose a …" dropdowns, whole-number arrows, unit decimals rule, Add another row, live sale total.
- [x] Lists: clickable rows, no wrapping of short values, More menu.
- [x] Phones: account links in the menu, Filters button, rows as cards.
- [x] Water theme; Home quick actions in Aqua instead of dark blue.
- [x] Printable bill on a sale.
- [x] Print sheets for what leaves the business: order to supplier (after Approve), money received receipt, return credit note, supplier payment slip (14 Dec 2026).
- [x] 1 L and 1.5 L sizes run the same chain as the 19 L bottle (plan, make, stock, sell, return, ledger); every size is counted in whole units (14 Dec 2026). Entered on the live test site.
- [ ] Follow-up: a printed customer order and a customer statement, if wanted. Stock received, batches and expenses stay internal.
- [ ] Follow-up: live price and total on the customer order form (only New sale has it).

### Phase 12 — Installable and offline app (steps 1, 2, 3a, 3b and 4 built)

Design and limits: `docs/offline-design.md`. Owner choices (2026-12-11): the whole ERP offline, as an installable web app (not native apps).

- [x] Step 1: install on desktop and phone, menu pages saved after sign-in, offline banner with the save time, "No connection" page, a form sent without a connection keeps what was typed, sign-out deletes the saved pages (`apps/offline/`, `static/js/pwa.js`).
- [x] Checks on SQLite: 501 tests (5 PostgreSQL-only skipped), ruff, migrations. Browser check with the server stopped.
- [ ] Owner and accountant confirm the offline rules in the design (dates, numbers, closed months, online-only actions).
- [x] Step 2 (new entries only): "Waiting to send" list, entries kept on the device and sent by themselves, repeat-safe sending, "Needs attention" list with the server's reason (`apps/offline/` middleware, model `OfflineEntry`, `outbox.js`; `static/js/pwa.js`, `waiting.js`). Edits to existing records and actions (approve, cancel, pay, receive stock, route loads and drops) stay online-only until step 3. New migration `offline.0001`.
- [x] Step 3a (deliveries on the road, chosen by the owner as the first kind of action): spot and pre-booked deliveries are kept on the phone and sent by themselves; the pages of a salesman's loads on route are saved ahead of time; the phone's time dates the delivery; the entry number replaces the one-time key of every form (this also fixes step 2, where two entries made from one saved page could be taken for one); a quantity with no field is an error. Accepting a load, check-in, settling cash, edits and cancels stay online-only (`apps/offline/rules.py`, `middleware.py`; `apps/route_sales/offline.py`, `forms.py`, `views.py`). No new migration. Browser check found and fixed a step 2 bug: a field named `method` broke the form handling.
- [x] Step 3b (edits and fresh data): the 25 edit forms of existing records can be kept on the device. The edit page carries a stamp of the record (its last save time); the server refuses an edit whose stamp is no longer the record's, with "was changed after this page was saved", and locks the record for the check. Rows saved with the record count. The saved pages refresh at once when the connection or the server comes back (no 6-hour wait), a page that stays open asks every minute while behind (one small question first), a page the server cannot build is skipped instead of stopping the refresh, and the menu shows "Saved pages updated …" with a "Refresh now" button (`apps/core/crud.py`, `apps/offline/rules.py`, `middleware.py`; `static/js/pwa.js`, `serviceworker.js` v3; `templates/app/shell.html`, `masterdata/form.html`). Actions on a record (approve, cancel, pay, receive stock) stay online-only. No new migration.
- [ ] Owner and accountant decide: may the actions (approve, cancel, pay, receive stock) also be kept offline now that the stale-record check exists (turning one on is one setting on its view)? Are the five proposed online-only edits right (chart of accounts, salary components, salary structure, commission plans, commission assignments)? Must the storekeeper wait for the salesman's "Waiting to send" to be empty before check-in (a delivery sent after the check-in is refused for good)?
- [x] Step 4 (lock and wipe): an optional PIN on the device (4 to 8 digits, stored as a salted hash) with an idle lock after 5 minutes and "Lock now"; the page behind the lock is hidden and kept as it was; five wrong PINs delete the PIN and the saved pages and leave only "Sign out"; saved pages are deleted when the server has not been reached for 7 days (the worker keeps the time of last contact apart from the pages and shows "Saved pages deleted" with a 503); unsent entries are kept by both. Optional settings `OFFLINE_IDLE_LOCK_MINUTES` (5), `OFFLINE_WIPE_AFTER_DAYS` (7), `OFFLINE_PIN_REQUIRED` (off); 0 turns the first two off (`static/js/lock.js`, `apps/offline/serviceworker.js`, `views.py`, `templatetags/offline.py`, `config/settings/base.py`, `templates/app/base.html`, `shell.html`, `static/css/app.css`, `static/js/pwa.js`). No new migration. 594 tests (5 PostgreSQL-only skipped), ruff, node checks, browser check on a scratch database.
- [ ] Owner decides for step 4: PIN required or optional; 5 minutes idle; 7 days; 5 wrong tries; unsent entries kept on a wipe; the PIN lasting only until the next sign-in. Known limits: a screen lock, not encryption; the wipe happens only when the app or its worker runs; a clock moved back delays it; the app switcher may show the last page; signing out offline leaves the server session valid up to 10 hours.
- [ ] Step 5 (optional): Windows `.exe` and Play Store package.
