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
- Contact phone, WhatsApp, email and address. These come from `.env` (`BUSINESS_PHONE`, `BUSINESS_EMAIL`, `BUSINESS_ADDRESS`, `BUSINESS_WHATSAPP`) and are hidden when empty.

## Sprint 2 decisions (master data)

- **Master data is edited only in the ERP screens, not in the Django admin.** Those screens enforce the audit log, the price lock and the permission checks; the admin would bypass them.
- **No deletes.** Records are deactivated, and choice lists offer only active records while keeping the value already saved on a record.
- **Opening balances are not on the customer and supplier records.** The ERD requires them to be journal-backed, so they will be entered as an opening journal in Sprint 5 (accounting).
- **Employee salary fields are deferred to payroll (Sprint 5).** Salary is sensitive and needs its own permissions. Salary structures are already effective-dated in the ERD.
- **Unit conversions have no effective dates**, a deviation from the ERD. Standard unit conversions do not change over time, and only one direction of each pair is stored.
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

## PostgreSQL setup (for the user)

Create a development role and database, then put the URL in `aquasure/.env`:

```
DATABASE_URL=postgres://aquasure:<password>@localhost:5432/aquasure
```

The role needs `CREATEDB` so the test runner can create its test database.
