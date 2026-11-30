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
