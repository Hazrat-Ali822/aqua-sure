# Findings and Decisions

## Environment (2026-11-30)

| Item | State |
| --- | --- |
| OS | Windows 11 |
| Python | 3.10.8 |
| Node | 26 |
| Git | 2.56 (the repository is not a git repository yet) |
| PostgreSQL | 18 service runs locally, but no passwordless access is set up and no credentials are known |
| Docker | Not installed |

Django 6.x needs Python 3.12 or later, so the project uses **Django 5.2 LTS**, which is supported until April 2028.

## Architecture decisions

1. **One Django project serves both the website and the ERP.**
   - It is one stack and one deployment, as SRS section 13 recommends (a modular monolith).
   - The website lives at `/` and the ERP at `/app/`.
2. **The ERP uses a server-rendered UI with Django templates.** SRS section 13 asks for this choice to be made before Sprint 1. Reasons:
   - It is the simplest secure option, with session authentication and CSRF protection built in.
   - The UI is not duplicated across two stacks.
   - Django REST Framework is added later, only when an API consumer exists (for example, a mobile route app).
3. **RBAC uses Django groups and permissions.**
   - Role names follow the SRS section 4 role table.
   - `manage.py sync_roles` is idempotent and is the single place where groups and permissions are assigned.
   - Every view enforces permissions on the server.
4. **Audit events are append-only.**
   - The model rejects updates and deletes.
   - On PostgreSQL, a database trigger also blocks `UPDATE` and `DELETE`.
5. **Login brute-force protection uses django-axes.**
   - An account is locked after 5 failures for the same username and IP pair, with a 15-minute cool-off.
   - The pair is used, rather than the username alone, so an attacker cannot lock out a real user.
6. **Contact form abuse protection** has three parts: a honeypot field, a cache-based limit of 5 submissions per IP per hour, and CSRF.
7. **Content-Security-Policy is set by a small middleware.**
   - Templates use no inline scripts or styles.
   - Google Fonts is the only third-party origin.
   - The Django admin is excluded from the policy because some admin templates still use inline styles in Django 5.2.
8. **Secrets come from environment variables or `.env`,** read with django-environ. `.env` is never committed.

## Design and accessibility decisions

- **Brand Aqua is not used for small text.** White on Aqua `#0796C7` has a contrast ratio of 3.4:1, which fails WCAG AA for normal-size text. Text links and button fills therefore use a darker Aqua, `#0678A0` (5.0:1 on white). Brand Aqua is kept for icons, borders, focus rings and large display text.
- **Dark blue is limited to the hero and the footer**, as the design brief asks. The call-to-action band uses a light ice gradient instead.

## Website content decisions

- The SRS confirms that AQUA SURE runs its own bottling plant and sells through route salesmen and deliveries, so the site presents a premium bottled-water brand with a strong delivery offer.
- An e-commerce storefront and a customer portal are out of scope (SRS 3.2). The site therefore has an enquiry form and no online ordering.
- No photography exists yet. The hero and product visuals are SVG illustrations: abstract light and bottle silhouettes, with no cartoon drops.

## Business facts the owner must confirm before go-live

These are written generically on the site and must not be published as claims until confirmed:

- The product range. The site shows 19 litre, 6 litre, 1.5 litre and 500 ml. Only the 19-litre size is confirmed, in the SRS.
- The purification steps listed on the Process page. They are a generic description, not certified claims.
- Any certification or licence (for example PSQCA or a lab-testing partner). None is claimed on the site yet.
- Service areas, delivery days and minimum orders.
- Contact phone, WhatsApp, email and address. These come from `.env` (`BUSINESS_PHONE`, `BUSINESS_EMAIL`, `BUSINESS_ADDRESS`, `BUSINESS_WHATSAPP`) and are hidden when empty. The phone number is the exception: it falls back to the owner's number, 0349 1804120 (2026-12-10), so it shows on every server without an `.env` edit. WhatsApp is still empty because the owner did not say that number is on WhatsApp.

## Sprint 2 decisions (master data)

- **Master data is edited only in the ERP screens, not in the Django admin.** Those screens enforce the audit log, the price lock and the permission checks; the admin would bypass them.
- **No deletes.** Records are deactivated, and choice lists offer only active records while keeping the value already saved on a record.
- **Opening balances are not on the customer and supplier records.** The ERD requires them to be journal-backed, so they will be entered as an opening journal in Sprint 5 (accounting).
- **Employee salary fields are deferred to payroll (Sprint 5).** Salary is sensitive and needs its own permissions. Salary structures are already effective-dated in the ERD.
- **Unit conversions have no effective dates**, a deviation from the ERD. Standard unit conversions do not change over time, and only one direction of each pair is stored.
- **Website prices are separate from the ERP price list, by design.** The owner gave them for the public site; they are typed in `apps/website/content.py`.
- **Price rules:**
  - The end date is inclusive.
  - Periods for the same variant, price type and customer cannot overlap.
  - A price that has taken effect can only be ended (yesterday at the earliest); to change an amount, add a new price.
- **On PostgreSQL, the price exclusion constraint needs the `btree_gist` extension.** It is a trusted extension, so a database owner can create it. Otherwise a superuser must run `CREATE EXTENSION btree_gist;` once.

## Sprint 2 assumptions the owner should confirm

- **Who may set selling prices.** Currently only the Owner role can add or change prices. Sales, Accountant and Salesman can view them.
- **Customer types:** household, office/business, retailer, distributor, walk-in and other.
- **Vehicle types:** pickup, van, truck, loader rickshaw, motorcycle and other.
- **Packaging types:** bottle, dispenser bottle, jug, carton/pack and other.
- **Role access to master data**, as listed in `apps/accounts/roles.py`. For example:
  - Purchasing manages suppliers and materials.
  - HR manages employees.
  - The Storekeeper can view warehouses but not change them.

## Sprint 3 decisions (purchasing, stock, production)

- **Costing is perpetual weighted average**, as SRS section 11 proposes; it still needs accountant approval.
  - Stock going out is valued at the current average.
  - Each balance keeps its exact PKR value, and issuing the last units takes the remaining value. Stock value therefore always equals the sum of the posted line totals, which keeps reconciliation with accounting (Sprint 5) exact.
- **Purchase cost excludes tax.** It is the unit price less the line discount spread over the ordered quantity. Tax is recorded on the order but left out of stock cost until the accountant decides the tax treatment (BR-010).
- **Rejected goods do not reduce what is still on order.** The supplier may replace them. Only accepted quantities count against the ordered quantity.
- **Batch cost is the actual material cost only.**
  - Overhead is excluded until the owner and accountant decide how to allocate it (SRS section 11).
  - The cost of rejected units is carried by the accepted units.
- **Quality checks are recorded, not enforced.** A failed check is flagged on the batch, but the person completing it decides the accepted quantity. The release policy for failed checks is the owner's decision.
- **Recipe supersession:** approving a new version ends the previous approved version the day before the new one starts. A recipe cannot start on or before an approved recipe that starts later.
- **Corrections:**
  - Only stock adjustments can be reversed in this sprint.
  - Reversing a receipt or a batch needs document-level rules (purchase order status, recosting) and is left for a later sprint.
  - Stock transfers between warehouses come with salesman loads (Sprint 4).

## Sprint 3 assumptions the owner should confirm

- **Who approves.** Only the Owner approves purchase orders and recipes. There is no rule yet stopping someone from approving their own order.
- **Stock adjustments are Owner-only.** This includes opening stock, count corrections, damage and loss. Storekeepers can view stock but not adjust it.
- **The Storekeeper posts goods receipts.** Purchasing Officers create orders but cannot receive them.

## Sprint 4 decisions (sales, payments, containers, routes)

- **Every delivery is a drop on a salesman load.**
  - A load is one trip: one vehicle and one responsible salesman.
  - A counter sale at the plant is an invoice without a delivery.
  - Deliveries therefore live in the `route_sales` app, not in a separate delivery app as the ERD suggests.
- **An invoice is posted when the goods are handed over.**
  - Its quantities leave stock at that moment, from the main warehouse (counter) or the vehicle (drop).
  - Each line keeps the cost the goods left at (FR-033).
  - There are no draft invoices and no invoice cancellation; corrections are sales returns.
- **Prices come only from the price list.**
  - Each customer now has a price list (retail, wholesale or distributor). A customer-specific price wins.
  - A pre-booked order keeps the price in effect on its order date.
  - There are no manual discounts and no sales tax yet. Discount authority and tax treatment are owner and accountant decisions (SRS section 11, BR-010).
- **Credit limit (FR-037, FR-071).**
  - A sale is blocked when the customer's balance after it would exceed the credit limit and the sale raises the balance.
  - Cash collected at the same time counts. A limit of 0 means cash only.
  - There is no approval override yet; the owner reviews the limit on the customer record.
- **Customer receipts (FR-034, FR-035).**
  - Each allocation links one receipt or one return credit to one invoice, with explicit foreign keys (ERD section 9).
  - Whatever is not allocated stays as customer credit and can be applied later.
  - A payment collected on a drop is applied to that drop's invoice first, then to the oldest open invoices.
  - Non-cash payments (bank transfer, mobile wallet, cheque) need a reference.
  - The customer balance is open invoices less unapplied receipts and return credits.
- **Sales returns (FR-036).**
  - Good stock goes back to a main warehouse and damaged stock to a damaged-stock location, both at the cost the goods left at.
  - The credit is applied to the same invoice first; the rest stays as customer credit.
  - A returned full bottle also comes off the customer's container holding.
- **Containers (FR-043 to FR-046).**
  - Containers are counted, not serialised. Container types are catalog data, and each returnable size names its container type.
  - Selling a returnable unit puts one container with the customer; empties come back at a drop or at the counter.
  - A customer's holding can never go negative. Opening holdings are entered as an owner adjustment.
- **Loads (FR-065 to FR-068).**
  - A salesman and a vehicle stock location have at most one open load. A partial unique index and the service both enforce this.
  - The first issue and every top-up are paired transfers at the weighted-average cost, so total stock value does not change.
  - The salesman accepts the load before any drop can be recorded.
- **Drops (FR-069 to FR-074).**
  - A drop is either planned (a pre-booked order put on the load) or a spot sale.
  - A drop may deliver goods, collect empties and collect a payment.
  - Goods refused at the door or not delivered stay on the vehicle.
  - Proof of delivery is the receiver's name and the time. Signature and photo upload are not built yet; file uploads need their own security review.
- **Check-in and settlement (FR-075 to FR-080).**
  - Check-in needs every planned drop posted or cancelled, and every product and container type must reconcile, or nothing is posted.
  - Good stock goes back to the source warehouse, damaged stock to a damaged-stock location, and short stock is charged to the salesman at cost.
  - Every load is checked in completely. Stock does not stay on a vehicle overnight.
  - Expected cash is the cash collected on the load's drops; non-cash receipts are shown separately and excluded. A shortfall becomes a cash shortage.
  - Route expenses and refunds paid from collected cash are not supported yet: the salesman hands over all cash (SRS section 11; expenses arrive in Sprint 5).
- **Crew visibility.** Salesmen and drivers see, and record drops on, only the loads they are crew on (matched through their linked sign-in account). Office roles have a "manage all loads" permission.
- **Not built in this sprint:**
  - accounting journals (Sprint 5)
  - refunds of customer credit, bounced cheques and supplier payments (Sprint 5)
  - recovery of shortages through payroll (Sprint 5)
  - refundable container deposits (policy not decided)
  - stock reservation (optional by policy)
  - a general warehouse-to-warehouse transfer screen; transfers happen through loads
  - invoicing a pre-booked order at the counter; orders are fulfilled through drops

## Sprint 4 assumptions the owner and accountant should confirm

- **Who does what:**
  - The Sales Officer takes orders, makes counter sales and puts orders on loads.
  - The Storekeeper creates loads, issues stock and checks in what comes back.
  - The Accountant records receipts, posts returns and settles route cash.
  - Only the Owner adjusts container holdings and waives shortages.
- **Route crew access.** Salesmen and drivers can view all invoices, receipts and customer balances, so they can collect dues on the route.
- **Shortage valuation.** Stock shortages are valued at cost. Empty-container shortages are counted but not valued until a policy is set.
- **Every load is settled the same day**, with all stock checked back in.
- **Walk-in sales** use one walk-in customer account with a credit limit of 0.
- **Empty-bottle stock at the plant** (company-side) is not tracked yet; only customer holdings and the load reconciliation are.

## Sprint 5 decisions (accounting, expenses, payroll, commission)

- **One posting service.** `accounting.services.post_journal` is the only code that writes journals. Each business document posts its journal inside its own transaction, so the document and the journal are saved together or not at all. Each source event has a unique posting key, so nothing posts twice.
- **Posting rules live in one file** (`apps/accounting/posting.py`), following ERD section 7. The account behind each rule is in the posting-rule map, seeded with the chart of accounts. The accountant should approve the map before go-live (BR-010).
- **Control accounts are kept by documents only.** These accounts are "system-controlled", and manual journals cannot use them:
  - inventory, receivables and payables
  - salesman cash, payroll payable, employee receivables and advances
  - sales, sales returns and cost of sales

  Each one therefore stays equal to its sub-ledger, and the reconciliation screen shows the comparison.
- **Corrections.** Posted journals are never edited (FR-059).
  - A manual journal is corrected by reversing it.
  - A document's journal is corrected by the document's own correction, such as a sales return or a stock adjustment reversal.
- **Periods** are calendar months, opened automatically by the first posting.
  - The accountant closes a month after it ends. Months close in order, and reopen from the latest.
  - Only the owner can reopen a month, and must give a reason (FR-060).
  - A posting dated in a closed month, or in any month before one, is rejected. This keeps closed balances fixed.
- **Journal numbers.** On PostgreSQL they come from a database sequence, so postings never queue or deadlock on the number. A posting that fails leaves a gap in journal numbers. Business document numbers stay gap-free.
- **Stock adjustment reversals** take stock out at the current average cost. The original entry against equity, gains or losses is reversed exactly, and any cost difference is posted as an inventory gain or loss.
- **Account types.** "Cost of sales" is added to the five ERD types, so the profit and loss shows gross profit. Accounts are flat, with no parent accounts; they are grouped by type and code.
- **Purchases are payable on receipt**, at the net cost that enters stock. There is no separate supplier bill document yet.
- **One inventory account per kind**: raw materials and finished goods. Moving stock between locations (loads, damaged stock) posts no journal, as ERD section 7 allows.
- **Route cash.** Cash collected on a drop is salesman cash in hand until the cash settlement. Non-cash route receipts go straight to the bank or wallet account.
- **Shortages.** Stock shortages are charged to the salesman at cost, as an employee receivable. Waiving a shortage writes off what is still outstanding.
- **Expenses** post nothing until approved. A payable expense is never booked as cash paid (FR-062). A route expense:
  - is paid from the load's collected cash
  - must be in a category allowed on routes
  - cannot exceed the cash still on the load
  - must be approved or cancelled before the cash settlement
- **Payroll.** Pay is monthly and not pro-rated.
  - A draft comes from the salary structure in effect and from any approved commission not yet paid.
  - HR adds bonus, overtime, corrections and recoveries.
  - Approval freezes the payroll, applies the recoveries and posts the accrual.
  - Payment happens once (FR-056).
  - A correction to an approved payroll goes into a later payroll as an adjustment line (FR-055).
- **Commission.**
  - **Basis:** a plan is based on invoice value, gross profit, quantity sold, quantity delivered on routes, or amount collected.
  - **Rules:** a percentage, an amount per unit, or a target bonus. A rule's range is a tier on the salesman's total for the period, and the lowest priority number wins.
  - **Each source line is commissioned once.** It keeps its rule, basis, rate and amount (FR-053).
  - **Returns** reverse the commission at the rate originally paid (FR-054).
  - **Effective dates:** plans are effective-dated through their assignments to salesmen.
- **Who does what:**

  | Role | Responsibilities |
  | --- | --- |
  | Accountant | Records and approves expenses; pays suppliers, payroll and advances; closes periods |
  | HR | Sets salaries and commission plans; prepares payroll; calculates commission |
  | Owner | Approves payroll and commission; reopens periods |
  | Salesman | Sees their own commission only |

## Sprint 5 assumptions the owner and accountant should confirm

- **Tax** is still not recorded anywhere (BR-010). Purchase tax stays out of stock cost and has no account.
- **Manufacturing overhead** is not in batch cost. A batch with no accepted output is a production loss.
- **Shortage policy:**
  - Stock shortages are valued at cost.
  - Empty-container shortages are not valued.
  - One payroll may recover any amount, as long as net pay does not go below zero.
- **Payroll:** no pro-rating for joiners and leavers, no tax deduction, and no attendance or leave records. Overtime and bonus are entered as amounts.
- **Commission:**
  - The period total decides the tier for all its lines.
  - A target bonus is paid once per plan and period.
  - Commission is earned when the invoice or collection is posted, not on delivery.
- **Segregation of duties** is by role only. The Accountant role can both record and approve an expense, and the system does not stop one person doing both. The owner may want a maker-checker rule.
- **Payroll deductions** (unpaid leave, fines, structure deductions) reduce salary expense. Statutory withholdings such as income tax or EOBI must be credited to a liability instead. They need an account and a rule from the accountant before they are used.
- **Supplier tax.** Payables are recorded at the net cost that enters stock, without purchase tax. If a supplier is paid an invoice that includes tax, the supplier shows an advance equal to the tax until the tax treatment is decided.
- **Opening balances:**
  - Customer and supplier balances need their own documents (an opening invoice or bill), because those ledgers are kept by documents.
  - Cash, bank and equity balances can be entered as a manual journal.
  - Opening stock is a stock adjustment.

## Not built in Sprint 5

- Customer refunds, bounced cheques and container deposits.
- Supplier bills separate from goods receipts, and payables ageing.
- Attendance and leave records.
- Year-end closing entries. Profit to date is shown in equity instead.
- File uploads for expense receipts, which need their own security review. The bill number is recorded instead.

## Hosting decision (2026-12-01)

- **Testing** runs on a PythonAnywhere free account with SQLite, using `config.settings.staging`:
  - **Same as production:** DEBUG off, secure cookies, environment secrets, the database cache and WhiteNoise.
  - **Database:** SQLite runs each transaction with an immediate write lock, so concurrent postings queue instead of failing with "database is locked".
  - **Refused databases:** MySQL is rejected because it is untested here.
- **HTTPS** is forced by PythonAnywhere's "Force HTTPS" switch. The app's own redirect and HSTS stay off by default, because PythonAnywhere's help pages do not say whether `X-Forwarded-Proto` reaches the app. A wrong assumption here would cause a redirect loop.
- **Client IP.** `NUM_PROXIES=1` is the starting value. The guide includes a check that the audit log shows real addresses and cannot be fooled by a client-sent `X-Forwarded-For`.
- **Test data only.** SQLite has no row locks, and the append-only triggers need PostgreSQL. The test site holds synthetic data only.
- **Production** later moves to proper hosting on PostgreSQL. `config.settings.production` still refuses any other database, and production starts with a fresh database.

## Sprint 6 decisions (reports, audit review, testing, deployment)

- **Reports** live in their own `reports` app.
  - They only read posted records and store nothing; each report group has its own permission.
  - Totals are built to agree with the ledger, and tests compare them:
    - net sales and cost agree with the profit and loss
    - the receivables balance agrees with accounts receivable
    - payables agree with accounts payable
    - closing stock value agrees with stock on hand
  - Payables are aged from the ledger, applying supplier payments to the oldest receipts first, because there are no supplier bills yet.
- **Receivables ageing** is as of today only. Ageing at a past date would need history that the invoices do not keep.
- **CSV exports** neutralise cells that a spreadsheet would treat as formulas (CSV injection). Numbers stay plain so they can be summed.
- **Who sees which report:**

  | Role | Reports |
  | --- | --- |
  | Owner, Accountant, Auditor | All |
  | Sales Officer | Sales and receivables |
  | Storekeeper | Routes and stock |
  | Production Supervisor | Production and stock |
  | Purchasing Officer | Payables and stock |
  | HR | Employee cost |
  | Salesman, Driver | None |

- **The security sweep** reads the URL configuration, so every new screen is tested automatically.
  - It found three screens that looked up a record before checking sign-in and permission. Bad IDs gave 404 while real IDs sent visitors to sign in, which told outsiders which payroll and expense numbers existed. These screens now load the record after the checks.
- **List screens** offer an Edit or Add link only when that page exists. A superuser holds every permission, and the stock list crashed for the owner once stock existed.
- **Performance:** with about 3,300 invoices and 19,000 journal lines, every main screen answered in under 60 ms on SQLite, except one account ledger of about 1,000 lines (341 ms). The SRS target is 2 seconds.
- **Backups:**
  - **Production:** a daily `pg_dump` in custom format, kept for 30 days and also copied off the server.
  - **Restore drill:** restore into a scratch database, then run `migrate --check` and `check_ledger`.
  - **Test site:** SQLite backups use SQLite's online backup.

## Phone menu (2026-12-01)

- On screens 860 px wide or less, the sidebar becomes a top bar: the logo and a "Menu" button.
- The button opens the navigation and account links as a drawer that slides in from the left over the page, with the page dimmed behind it (the owner chose this over a menu that pushes the page down). The close button, a tap on the dimmed page, or Escape closes it and returns focus to the "Menu" button.
- While the drawer is open, the page behind it is `inert` and does not scroll. A closed drawer is `visibility: hidden`, so its links are out of the tab order. If the screen widens past the phone breakpoint, the drawer closes, so the page is never left inert.
- The script is `static/js/app.js`, an external file, since the Content-Security-Policy allows no inline scripts. Without JavaScript the button stays hidden and the menu stays open below the logo, so no one is locked out of navigation.
- Wider screens keep the full sidebar unchanged.

## Flash message styles (2026-12-01)

- Since Sprint 1 the ERP shell showed every flash message in the green success style, so an error such as "LD-000001 is settled." looked like a success.
- Each message now takes the style of its level (`templates/app/shell.html`):
  - **Error:** the red error style, with `role="alert"`.
  - **Success:** the green success style, with `role="status"`.
  - **Info and warning:** the neutral info style, with `role="status"`. The code raises no warnings today, so there is no separate warning style.
- The public website's contact page only raises success messages, so it was left unchanged.

## Folding sidebar groups (2026-12-01)

- The owner asked for the sidebar groups (Sales, Routes, Accounting, Payroll, Purchasing, Production, Inventory, Master data, Administration) to stay closed and open only when their heading is clicked. Dashboard, Website enquiries, Reports and Audit log stay visible at the top.
- Each group is a native `<details>` element, so it opens and closes on click or with the keyboard without JavaScript, and screen readers announce whether it is open.
- The group holding the current page starts open, so the highlighted link is never hidden. The template marks it with the `one_of` filter (`apps/core/templatetags/navigation.py`), which matches whole `nav_key` values only, so "accounts" does not match "chart_of_accounts".
- A test renders the shell for every `nav_key` in the template and checks that only the group holding that page is open, so a link added to a group later can't be left out of its group's list.
- The same groups fold inside the phone drawer.

## PostgreSQL setup (for the user)

Create a development role and database, then put the URL in `aquasure/.env`:

```
DATABASE_URL=postgres://aquasure:<password>@localhost:5432/aquasure
```

The role needs `CREATEDB` so the test runner can create its test database.

## Logo (2026-12-10)

- The logo is now the drop from the Aqua Sure bottle label: the drop on a Deep Ocean tile (`#063B5C`) with a Crystal Cyan drop, and the name written "Aqua Sure" as on the label. It was two waves and "AQUA SURE". It was redrawn as SVG from a photo of the bottle (`templates/website/_logo_mark.html`, `static/img/favicon.svg`), so the drop shape is close, not exact. The owner asked for the site's own colours, not the label's purple (first built in purple, changed the same day). An original logo file (SVG or a large PNG) would replace it exactly.
- The logo shows in the website header and footer, the sign-in and locked-out pages, the app sidebar, printed invoices and the browser tab icon.
- The real label is purple, but the logo uses the site colours on the owner's instruction. The product drawing on the home page (its bottles have a navy label) was not touched.

## Phone number (2026-12-10)

- Phone 0349 1804120 shows in a slim Deep Ocean bar above the header on every public page ("Call us"), in the footer and on the contact page, and on printed invoices. Tapping it dials (`tel:03491804120`; spaces are dropped by `business_phone_url` in `core/context_processors.py`).

## Installable and offline app (2026-12-11)

- The owner asked for desktop and phone apps that work offline, send entries by themselves when the internet is back, and bring the newest data to both. Chosen: the whole ERP, as one installable web app. Native apps were not chosen. I advised starting with the field work (sales, deliveries, payments, bottle exchange); the owner kept the whole ERP, so it is built in steps (`docs/offline-design.md`).
- Because pages are drawn on the server, offline means saved copies of pages plus (step 2) a queue of entries. New searches, filters and reports need the server; the last saved copy shows with its save time.
- **Needs the owner and accountant** before step 2: an offline entry keeps its device date and is refused if that month is closed; document numbers are given on arrival; refused entries wait in "Needs attention"; closing a month, payroll and user and role changes stay online-only (proposed). Full list in the design.
- **Risk to tell staff:** saved pages sit unencrypted on the device. Use a screen lock. Sign-out, or reaching the sign-in page, deletes them. iPhone clears an unused website's data after 7 days unless it is added to the Home Screen.
- Step 1 does not save entries for later. Offline, a form keeps what was typed and asks the user to press the button again when the connection is back.
- **Step 2 (2026-12-11) keeps new entries only.** An entry that adds a record (expense, sale, customer, stock adjustment, and so on) is kept on the device when the server cannot be reached, shown under "Waiting to send" and sent by itself. Changes to an existing record and actions on one (approve, cancel, pay, receive stock, route loads and drops) are not kept yet: they need the check that the record was not changed meanwhile (step 3). Month close and all payroll steps stay online-only. **Decision for the owner and accountant:** is that the right order, or should field actions (route drops, cash settlement) come first? The rules in the design were built as proposed; nobody has signed them off.
- A refused entry does not hold back the ones after it. It stays under "Needs attention" with the server's reason; "Try again" sends it again under the same number (nothing was posted, so this is safe), "Remove" deletes it. The owner or accountant can only see their own device's list; there is no central list of unsent entries yet.
- An entry belongs to the person who made it: another person signing in on the same device does not see or send it. Signing out with entries still on the device asks first.
- **Step 3a (2026-12-11): deliveries on the road, the first actions kept offline.** The owner chose field actions first. Kept: the spot-delivery form and the form for a pre-booked order. Not kept: accepting the load (needs the load on route before the pages can be saved), check-in and settling cash (they work from the deliveries the server holds; settling before a salesman's deliveries arrive would book a false cash shortage against them), and all edits. I told the owner that cash settlement therefore stays online. No general "record changed meanwhile" check was needed for deliveries: the posting service already re-checks the load, the planned drop, the stock and the month under a lock.
- **Bug found in step 2:** every form with a hidden one-time key (sales, payments, stock adjustments, deliveries and others) carries the same key on every saved copy of its page, so the second of two entries made from one copy was taken for a repeat and dropped while the answer said "sent". The server now makes the entry number the key, and a saved copy opened in the browser gets new keys (otherwise a copy saved after its page was sent still holds a used key, and a delivery sent from it with the connection back would be taken for a repeat); a test lists every such field in the project and keeps the two lists equal. Also found in the browser: a field named `method` hid the form's own `method` property, so the page script failed and the entry was sent the ordinary way instead of being kept (the payment forms had this since step 2).
- **Risk to tell staff:** if the storekeeper checks a load in while the salesman's deliveries are still on the phone, those deliveries are refused for good, because the load is no longer on route. The check-in page says to wait until "Waiting to send" is empty. The phone's time is accepted from 14 days ago up to now and not before the load was accepted; otherwise the delivery is dated when it arrives. Prices come from the price list when the delivery arrives.
- **Step 3b (2026-12-11): edits kept offline, and fresh data.** An edit of an existing record can now be kept on the device if its page was opened online first. The edit page carries a stamp (the record's last save time). An edit sent from the device is accepted only when the stamp is still the record's; otherwise it is refused and listed under "Needs attention" with "was changed after this page was saved. Open it again, look at the changes, and enter yours again." (The change can be somebody else's or an earlier entry made from the same saved page.) A page saved before the stamp existed has none and is refused the same way. The record is locked for the check, so two kept edits from one saved page cannot both pass. An edit sent the ordinary way is not checked. All 25 edit forms share one base view, and the six with inline rows (customer, product, recipe, commission plan, purchase order, sales order) are covered because the form saves the record itself every time.
- **Left online-only on purpose:** actions on a record (approve, cancel, reverse, pay, receive stock, mark bottles made, accept, check in, settle, issue). Their result depends on more than the one record, and a stale page can send the wrong amount. **Decision for the owner and accountant:** keep them online-only, or allow some. Turning one on is one setting on its view plus a stamp on its form.
- **Proposed, not signed off:** five edits are online-only as well: the chart of accounts, the two parts of the salary setup (salary components and structures) and the two parts of the commission setup (plans and assignments), because changing them for a device that was offline for a day can change what other entries mean. The other 20 edit forms are kept. There is no screen in the app for users or roles (they are managed in the administration site, outside `/app/`).
- **Fresh data.** The old rule saved the menu pages again only after 6 hours, so a phone that came back online waited out the time, and a server that had been down was not noticed at all. Now a refresh runs when the page opens and an hour has passed, and at once when the device was "behind": offline, the server could not be reached for a refresh, a check or a send, or a page was shown from the saved copies. A page that stays open asks every minute while behind, because the browser's `online` event does not fire when only the server was down. The menu shows "Saved pages updated …" (or "Showing the pages saved …" while behind) and a "Refresh now" button. The worker marks answers from saved copies with a header, and the page treats that, and a 502, 503 or 504 from the server's front door, as "away": the refresh stops and the device stays behind. Any other error from a page (404, 500) skips only that page, so one bad page cannot keep the others from being refreshed or make the open page repeat the whole refresh every minute (found by the advisor; checked on a scratch server where one page always fails). The open page asks the small "who is signed in" question before it starts a refresh. A page asked for in the background gets 30 seconds, not 6, before it counts as unreachable.
- Checked in the browser on a scratch database: an edit kept with the server stopped was refused after somebody else had changed the same customer, and the customer kept the other person's change; a second edit, to a record nobody else touched, was sent by itself and applied; one refresh ran when the server came back; an open page noticed the server was back within a minute; "Refresh now" worked and, with the server stopped, said it could not and kept the old time; the menu line fits at 375 px. Not checked: iPhone, several tabs at once (the browser lock), PostgreSQL, real PythonAnywhere.
- **The row lock does nothing on SQLite** (the PythonAnywhere test site), where the database allows one writer at a time anyway; it matters on PostgreSQL, where it is not tested here (the tests check that the lock is asked for, inside a kept entry only).
- **Test note:** the stamp is a time. On Windows the clock ticks every few milliseconds, so two saves in one test could carry one stamp; the new tests put the first save an hour back. On the servers' clock this is not a case to plan for.
- **Step 4 (2026-12-11): lock and wipe.** Two protections for a device that is lost, left open or unused. (1) An optional PIN: the person sets 4 to 8 digits from the menu; the app locks after 5 minutes without use and on "Lock now"; a locked page is hidden and kept as it was (a half-typed form survives); the PIN is stored only as a salted PBKDF2-SHA-256 hash in the browser and never goes to the server; five wrong tries delete the PIN and the saved pages and leave only "Sign out". The script (`static/js/lock.js`) is in the page head without defer so the page is hidden before it is drawn; idle time is judged from stored times (so a sleeping tab or a page restored from the back button still locks), and every open window locks and unlocks together. (2) A wipe: the worker keeps the time it last got a real answer from the server, apart from the saved pages; when a saved page is asked for and that time is older than 7 days the pages are deleted and a "Saved pages deleted" notice (status 503) is shown. Unsent entries are kept by both, because they are the only copy of that work (decision to confirm).
- **Bug found in the browser check:** after the wipe the page script still believed it had the pages (its saved-time key was newer than nothing), so they were not saved again after the next sign-in. The worker now notes the time of a wipe and the page script compares it with its own saved time and saves everything again.
- **Limits to tell the owner:** this is a screen lock, not encryption. Anyone who can read the browser's storage (developer tools, a program on the device) can read the saved pages and try short PINs against the stored hash without the five-try limit. The wipe only happens when the app or its worker runs; moving the clock back delays it. The phone's app switcher may show a picture of the last page. Signing out with no connection deletes the pages and the PIN on that device but the server session stays valid until it ends (10 hours) or the person signs out online. The PIN is cleared when the sign-in page is reached, on purpose, so a PIN is never left for the next person; a person who forgot it signs out and sets a new one.
- **Decisions for the owner:** PIN required (`OFFLINE_PIN_REQUIRED=True`) or optional; idle minutes (`OFFLINE_IDLE_LOCK_MINUTES`, 5); wipe days (`OFFLINE_WIPE_AFTER_DAYS`, 7); the limit of 5 wrong tries (fixed in the script); keeping unsent entries on a wipe; the PIN lasting only until the next sign-in. Defaults were chosen as proposals; nobody has signed them off.
- Checked in the browser on a scratch database: a PIN set (the stored record holds a salt and a hash only), "Lock now", a wrong PIN with the tries left, the right PIN with the typed text still in the field, a page opened while locked, two windows locking together and unlocking together, a back-button return after the idle time, five wrong PINs (PIN and saved pages gone, six unsent entries still there, only "Sign out" offered, sign-in page cleared the keys), a wipe after 8 days without contact with the server stopped (notice shown, page cache gone, entries kept), pages saved again after the server and sign-in came back, the lock panel at 375 px, and the "PIN required" setting (only the "Set a PIN" panel, no cancel; saving a PIN showed the page; "Lock now" and the right PIN showed it again with the typed text in place). Not checked: iPhone, a browser that cannot hash, the app switcher picture.

## 2026-12-15 — One list for the menu

`aquasure/apps/core/menu.py` is the single source for the ERP menu: the left sections, the top-bar tabs and the list of pages saved for offline use all come from it. To add a page, add a `Page` line there (label, URL name, permission, the `nav_key` its views set); the menu, the tabs and the offline list follow, and `apps.dashboard.tests.test_navigation` fails if the page's heading does not match its label or its `nav_key` is not found. Unsent entries are in IndexedDB, so raising the worker version (v5) clears saved pages but never waiting entries.

## 2026-12-15 — Users are managed in the app, not on the Django admin site

The owner adds people, gives roles, sets passwords and turns sign-in off under Setup > Users; the Django admin site is not linked anywhere. Decisions: roles come only from `roles.py` (several allowed); the superuser account is not editable from this screen, and nobody can change their own roles or sign-in there (so the owner cannot lock themselves out); a password typed here never goes to a device's queue of unsent entries; the activity log never holds a password. Open: if the only owner forgets their password, only the setup account (a superuser, using the admin site or the command line) can reset it; with two owners, one sets the other's.

## 2026-12-15 — Ready bottles come only from Bottles made

Stock means material (bought, then used up by making); Inventory means ready bottles for sale. The only way bottles enter inventory is saving Mark bottles made; Adjust stock can no longer add a bottle size, only remove (damage, loss, count shortage), and a reversal of such a removal still puts the bottles back. Decided by the owner (2026-12-15, "Block fully"): bottles are never added by hand, not even as opening stock, and a count that finds more bottles than the books cannot be entered either. Bottles already on hand on the first day are not entered; if that ever has to change, the owner decides again. `docs/production-checklist.md` (section 4, opening balances) lists stock adjustments for materials only.

## 2026-12-17 — Bottles can also be added by hand (replaces "Block fully" above)

The owner asked for the section to be called Inventory and for bottles to be added by hand as well as through Make bottles. **Inventory > Add bottles** posts a stock adjustment with its journal, by anyone who may adjust stock. Reasons: filled before the system (opening balance equity) or found by counting (inventory gains); the cost of one bottle is required. It takes no material out of stock, so bottles added this way instead of through Make bottles leave caps and labels overstated; the page says so. A wrong entry is reversed from Stock history. Adjust stock still refuses bottles.

## 2026-12-15 — Customer type, vehicle type and packaging type are free text (departure from ERD v1.1)

The ERD lists these as fixed enumerations. They are now plain text (up to 60 letters) with a list of usual names offered on the form, because no code branches on them and the owner must be able to name a kind of customer, vehicle or packaging that is not in the list. The values that the books or stock depend on (statuses, payment method and mode, godown type, price type, account types, sales channel, return condition, adjustment and shortfall reasons) stay fixed on purpose. `source/build_erd.py` is not changed; change it when the ERD is next rebuilt.

## 2026-12-15 — Extra access for one person on the Users screen (departure from "roles alone")

Until now what a person may do came from their roles alone (`roles.py`, applied by `sync_roles`). The owner asked to give each person their own access: one may only look, another may add, another may edit. Decisions:

- **Kept in the person's own permissions** (`user.user_permissions`), not in new tables or new roles. Django adds them to the permissions of the person's roles, so the menu, lists, forms and the offline page list needed no change, no migration was made, and `sync_roles` (which rewrites roles only) leaves them alone.
- **Areas and levels:** `ACCESS_AREAS` in `roles.py`, built from the same bundles the roles use. An area has View, then Add (View + add new), then Change (View + add + edit); each level includes the one before. 19 areas, in menu order.
- **No "delete" level.** The app never deletes (records are turned off, documents are reversed, the foreign keys are protected, the activity log is append-only), and `roles.py` already says no role gets delete permissions. The `delete_*` permissions exist in the database but no table row may give them (a test checks this). Editing includes turning a record off with the Active box, which is what a delete would have been used for.
- **Left with the roles on purpose** (a test lists the words): the Users screen, selling prices, approving, paying, settling, closing or reopening a month, stock adjustments, journals, route loads and deliveries, customer and supplier payments, salaries and commission, and the reports. Add a column for any of them only if the owner asks.
- **A person needs a role or some access** (not both). The roles box is no longer required; the form says "Choose at least one role, or give some access below."
- **Only the permissions named in the areas are touched** when the owner saves; any other permission a person holds (for example given on the administration site) is kept. Nobody can change their own access (as with their own roles).
- The Users list has a column "Extra access"; the activity log keeps "extra access" before and after.
- Open: the owner may later want named sets of access ("Shop viewer") to reuse for several people; that would be new roles made on a screen. Not built.

## 2026-12-17 — Shorter sales path: choices that change a business rule

The owner asked to shorten the sales path. These choices were made while doing it; the owner can reverse any of them.

- **The salesman's first delivery accepts the load.** Reason: it removes a button. Cost: the salesman no longer confirms the stock received before leaving, and a stock shortage is charged to them. FR-066 still says the salesman confirms the stock; their own delivery is now that confirmation. Not changed in the SRS.
- **Left-over return credit pays the customer's oldest unpaid sales.** Before, it paid only the returned sale and the rest waited as credit until somebody applied it.
- **The channel of an order is not asked.** An order with a salesman is a salesman order. Editing an old order recalculates it the same way.
- **End of day needs both permissions** (check in and settle), so the storekeeper and the accountant keep two separate people and screens. Anything that stops the cash part, such as a draft route expense, stops the whole screen.

## 2026-12-17 — Shorter data entry

- Approval is still a separate, explicit act: "Save and approve" is a second button next to Save (expenses, orders to suppliers), shown only to someone who holds the approve permission, and it calls the same approval service. Plain Save still leaves a draft. Unlike customer orders, nothing is approved just by saving, because an approved expense cannot be edited.
- An entry kept on a device and sent later is never approved by that button; it is saved as a draft with a message.
- Left as they are on purpose: stock adjustments (owner only), the three-role salary steps, recipe approval.


## 2026-12-17 — Empty bottles and the shorter sale

- Owner's rule: a walk-in takes no returnable bottle away without a name and a phone number. A swap (empties given back for all the full ones) needs neither. Enforced in `post_container_transactions`, so it holds at the counter and on a delivery; owner corrections are not blocked. A phone number already known reuses that customer. The new customer is cash only.
- Empties received on the new screen name the giving they are against (`ContainerTransaction.against`). Empties taken at a sale or delivery, and older records, name none and count against the oldest giving (`pending_issues`), so pending numbers always add up to what the customer holds.
- New permission `containers.receive_empties` (owner, sales officer, storekeeper). Corrections stay owner only.
- The walk-in is the customer whose type is "Walk-in (unregistered)"; the sale screen chooses it when there is one.

## 2026-12-17 — Choosing dates

- One helper, `apps/core/periods.py`, feeds reports, lists, accounting reports, Profit and production and Home.
- No range on purpose: Trial balance, Balance sheet, the who-owes reports and stock or bottle balances show one day's position; master data has no date. Staff cost goes by salary month, so it offers only the two month choices.
- Monthly records (salaries, commission) match any chosen date inside their month.
- The Home profit card stays monthly so that it agrees with Profit and production.
- "Yesterday" was removed from the report buttons; Custom covers it.

## 2026-12-17 — Buying steps

- Approval of an order stays (SRS 6.1). "Place order" only presses save and approve together, for someone who may do both.
- History replaced the "Material that arrived" tab; that list is still behind the Home card.
- A part-received order can be closed with a reason (status Closed, owner asked for it). Nothing is posted, since only accepted goods ever entered stock or the payable. The order total stays the ordered amount. Closing cannot be undone: order the rest again if it is needed.

## 2026-12-31 — Website videos

- Stock footage is from Pexels (free for commercial use): videos 36044316, 36968920, 8720278, 7681395. It is not the AQUA SURE plant, so the video and its caption say "Representative footage". The truck is our own drawing.
- Replace with the owner's own footage when it arrives.
- 2026-12-31: the owner asked to hide the 6 L bottle for now (labels say 5.5 L; size still to be settled).
