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

- Nothing committed yet for Sprint 4.
