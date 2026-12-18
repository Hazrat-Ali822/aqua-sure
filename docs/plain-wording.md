# Plain wording

New screens must reuse these words, so the same thing is never called by two different names.

## Sidebar

| Group | Old name | New name |
| --- | --- | --- |
| Home | Dashboard | Home |
| Buying | Purchase orders | Orders to suppliers |
| Buying | Goods receipts | Stock received |
| Buying | Supplier payments | Payments to suppliers |
| Making | Batches | Bottles made |
| Making | Recipes | Recipes |
| Making | Quality parameters | Quality checks |
| Stock | Stock on hand / Stock in godown | Material stock (caps, empty bottles, labels) |
| Inventory | Stock on hand / Stock in godown | Bottle inventory (finished bottles), its own section so it is never mixed up with the material |
| Stock | Stock movements | Stock in and out |
| Selling | Sales orders | Customer orders |
| Selling | Invoices | Sales |
| Selling | Returns | Returns |
| Selling | Payments | Money received |
| Selling | Customer accounts | Customer balances |
| Selling | Containers | Bottles with customers |
| Delivery | Loads | Salesman loads |
| Delivery | Drops | Deliveries |
| Delivery | Shortages | Salesman shortages |
| Expenses and salary | Expenses | Expenses |
| Expenses and salary | Payroll | Salaries |
| Expenses and salary | Salary structures | Salary setup |
| Expenses and salary | Salary advances | Advances |
| Expenses and salary | Commission | Commission |
| (top level) | (new) | Profit and production |
| (top level) | Reports | Reports |
| Setup | Master data | Setup |
| Setup | Warehouses | Godowns |
| Setup | (new) | Users |
| For accountant | Journal entries | Journal entries |
| For accountant | Chart of accounts | Chart of accounts |
| For accountant | Periods | Month closing |
| For accountant | Trial balance | Trial balance |
| For accountant | Profit and loss | Profit and loss |
| For accountant | Balance sheet | Balance sheet |
| For accountant | Reconciliation | Ledger check |
| For accountant | Audit log | Activity log |
| (top level) | Website enquiries | Website messages |

The menu shows only these section names; the pages of the open section are tabs along the top of the page. People who sign in are added under Setup > Users (the Django admin site is not linked from the menu).

## Users

| Word | Meaning |
| --- | --- |
| Role | What a person is allowed to open and do (Salesman, Accountant, ...). A person can have more than one. |
| Can sign in | Turn it off when somebody leaves. Their records stay; they just cannot sign in. People are never deleted. |
| Set a new password | The owner types a new password for somebody else; that person is signed out everywhere. You change your own with Change password in your profile menu. |
| Full access (setup account) | The account made when the system was set up. It is shown in the list but changed only by the person who set up the system. Not the same as the role Owner / System Admin. |

## Page and button names

Every list, create, edit, detail and report page uses the same name as its menu link (for example "Stock received", "New stock received", "Bottles made"). Action buttons use plain verbs ("Save", "Approve", "Receive stock", "Mark bottles made"). A new-record form also has "Save and add another"; an expense has "Save and approve", and an order to a supplier "Place order", for someone who may approve. Dated reports have "Today", "Yesterday", "This month" and "Last month".

Report columns: "Earned on bottles" (not "Gross margin"), "Sales made" (not "Invoices"), "Credit not used" (not "Unapplied credit"), "Total to collect", "Still to pay".

## Report titles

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

"Profit and loss" keeps its name because the page accepts any date range.

## Profit and production page

The owner's page for one calendar month (`reports:profit_production`). Its figures use these names; the accountant's names are shown for reference only.

| Where | Accountant's name | Owner's name |
| --- | --- | --- |
| Money this month | Revenue (total) | Money from sales |
| Money this month | Cost of sales | Cost of bottles sold (one line per account name under it) |
| Money this month | Operating expenses | Other costs (one line per account name, largest first) |
| Money this month | Net profit / Net loss | Profit / Loss (the word is always written; red only repeats it) |
| Bottles made this month | Planned / Actual / Accepted / Rejected | Should make / Made / Good / Bad |
| Bottles made this month | Shortfall reason | Why fewer? |
| Bottles made this month | Cost per accepted unit | Cost per good bottle |
| Bottles sold this month | Net sales / Cost / Gross margin | Money from sales / Cost of these bottles / Earned on bottles |
| Bottles sold this month | (ledger amounts not on an invoice line) | Other sales income and costs (not by product) |
| Home card | Net profit for the month | Profit this month / Loss this month |

## Form labels

Daily forms use these labels. Model names, list columns and admin keep their old names. The bill wording on the Money received page also shows on the apply-credit page.

| Form | Old label | New label |
| --- | --- | --- |
| Order to supplier | Warehouse | Deliver to godown |
| Order to supplier | Expected date | Expected delivery date |
| Order to supplier | Raw material | Material |
| Order to supplier | Ordered qty | Quantity |
| Order to supplier | Unit price (PKR) | Price per unit (PKR) |
| Order to supplier | Discount / Tax | Discount (PKR) / Tax (PKR) |
| Receive stock | Warehouse | Godown |
| Receive stock | Received date | Date received |
| Receive stock | `<material>` accepted | `<material>: good quantity` (help: Goes into stock.) |
| Receive stock | `<material>` rejected | `<material>: rejected quantity` (help: Not taken into stock; stays on the order.) |
| Receive stock (table) | Accepted / Rejected | Good quantity / Rejected quantity |
| Plan bottles to make | Warehouse | Godown (help: Material is taken from this godown, and good bottles go into it.) |
| Plan bottles to make | Production date | Date |
| Plan bottles to make | Planned output (units) | Bottles to make |
| Mark bottles made | Actual output | Bottles made (help: All bottles filled, good and bad.) |
| Mark bottles made | Accepted (enters stock) | Good bottles (go to inventory) |
| Mark bottles made | Rejected (kept out of stock) | Bad bottles (kept out of inventory) |
| Mark bottles made | `<parameter>` remarks | `<parameter>` notes |
| Mark bottles made (error) | Accepted plus rejected output must equal the actual output. | Good bottles plus bad bottles must equal bottles made. |
| New sale | Sell from | Sell from godown |
| New sale | Invoice date | Sale date |
| Money received | Apply to `<invoice>` | Put towards bill `<invoice>` |
| Money received (table) | Apply to open invoices / Invoice / Apply (PKR) | Put towards open bills / Bill / Put towards (PKR) |
| New expense | Category | Type of expense |
| New expense | (new box) | Or type a new type of expense |
| Expenses | Categories | Types of expense (New type of expense) |
| New expense | Expense date | Date |
| New expense | Description | What it was for |
| New expense | Payee | (taken off the form; an older expense that has one still shows Payee on its page) |
| New expense | Amount | Amount (PKR) |
| New expense | Payment mode | How it was paid |
| New expense | Paid from | Paid from (cash or bank) |
| New expense | Load | Salesman load |
| New expense | Receipt reference | Bill or receipt number |
| Salesman load | Load date | Date |
| Salesman load | Vehicle location | Vehicle |
| Salesman load | Source warehouse | From godown |
| Salesman load | Route area | Area |
| Salesman load | Remarks | Notes |

Labels that were already plain stay as they are (for example "Paid by", "Received by", "Payment collected (PKR)", "Product", "Customer").

## Detail pages and messages

| Where | Old | New |
| --- | --- | --- |
| Bottles made (detail) | Warehouse / Planned output / Actual output / Accepted / Rejected / Cost per accepted unit | Godown / Should make / Made / Good / Bad / Cost per good bottle |
| Bottles made (materials) | Planned / Actual / Unit cost | Should use / Used / Cost each |
| Bottles made (messages) | Batch PB-... planned. / Batch PB-... completed and posted to stock. | Plan PB-... saved. / Bottles saved and added to inventory (PB-...). |
| Stock received | Post goods receipt / Goods receipt GRN-... posted. | Save stock received / Stock received and added to the godown (GRN-...). |
| Sales (detail) | Invoice SI-... posted. / Invoice date / Goods left from / Cost of goods | Sale saved (SI-...). / Sale date / Sold from godown / Cost of these bottles |
| Profit and production | "this month" always | "this month" for the current month, otherwise the month's name ("Money in November 2026") |
| Bottles made (other messages) | Batch PB-... cancelled. / Batch PB-... is not open for completion. / Cancel batch | Plan PB-... cancelled. / The bottles for plan PB-... are already saved, or the plan was cancelled. / Cancel plan |
| Mark bottles made (materials column) | Planned | Should use |
| Stock received (detail) | Warehouse / Accepted / Unit cost / Accepted value | Godown / Good / Cost each / Value of good quantity |
| Order to supplier (detail) | Accepted (column) / Warehouse (receipts table) | Good / Godown |

Unit prices and costs on these pages show 2 decimals with "PKR" (stored values keep 4). Under tables with a rounded "Cost each", a line says the total uses the exact cost. Counts read "1 bottle", "2 bottles".

## Headings, buttons and messages (second pass)

| Where | Old | New |
| --- | --- | --- |
| Every setup list and form | Add ... (button and page heading) / Edit warehouse | New ... / Edit godown |
| Godown form | Add warehouse / Warehouse type / Default warehouse / Warehouse "…" added. | New godown / Godown type / Default godown / Godown "…" added. |
| Order to supplier form | Add purchase order / Purchase order "…" added. | New order to supplier / Order to supplier "…" added. |
| Money received | Record payment (first screen and buttons) / Payment RCT-... recorded. | Money received / Save money received / Money received and saved (RCT-...). |
| Payments to suppliers | Record payment / Supplier payment SP-... recorded. / Posted | Save payment / Payment to supplier saved (SP-...). / Paid |
| Stock received (status) | Posted | Received |
| Route | You can now record drops. / Drop DL-... posted. | You can now record deliveries. / Delivery saved (DL-...). |
| Home | 489.600 planned | 489.6 planned |
| Home (salesman) | Your account has no work areas yet | A Salesman loads button |

## Third pass (screen review, 10 December 2026)

Rules for every screen:

- A button that makes a new record starts with **New** ("New expense", "New advance", "New payment to supplier"). A button that acts on a saved record uses a plain verb ("Approve", "Pay", "Receive stock").
- Dates read **8 Dec 2026**, and times **8 Dec 2026, 14:14** (`apps/core/formats.py`, and `DATE_FORMAT` in settings). Date boxes in forms keep the browser's own format; CSV files keep 2026-12-08.
- Dropdowns start with "Choose a …" ("Choose a customer"), never with dashes.
- Empty lists say "No … yet." with the page's own name ("No customer orders yet.").
- A dropdown whose record may be missing offers a way to add it, never a dead end:
  - for a simple list (a category) a box follows it: "Or type a new category". Choose one or type one, not both. A name that already exists is used, not added twice.
  - for a bigger record (a customer, a supplier, a unit, an employee) a link under it says "Add a new customer" and so on, and brings the person back with the new one chosen. It shows only to someone who may add that record.
- A type that is only a label (customer type, vehicle type, packaging) is a text box that offers the usual names and the ones already used: "Pick one, or type your own. Clear the box to see the whole list."
- A box that offers what is already saved (the address, area and city of a customer, the address of a supplier) says under it: "Type it, or start typing to pick one already saved." Anything new can still be typed.

| Where | Old | New |
| --- | --- | --- |
| Expenses | Record expense | New expense |
| Payments to suppliers | Pay supplier | New payment to supplier |
| Salaries | Open payroll period | New month of salaries |
| Salary setup | Add salary line | New salary line |
| Advances | Pay advance | New advance |
| Bottles with customers | Container ledger / Record adjustment | Bottles in and out / New bottle correction |
| Stock in godown | Stock movements (button) / Warehouse (column) | Stock in and out / Godown |
| Stock in and out | Warehouse / Posted by / Posted at / Posted | Godown / Saved by / Saved at / Saved |
| Stock received | Purchase order / Warehouse (columns) | Order to supplier / Godown |
| Bottles made | Batch (column) | Plan |
| Sales, returns, customer balances | Invoice (column) / Route drop / Posted by / Record payment | Sale / Delivery / Saved by / Money received |
| Deliveries | Drop (column) / Drops (section) | Delivery / Deliveries |
| Prices / Products | Variant / Active variants | Size / Sizes in use |
| Expense and salary payment forms | Record payment (button) | Save payment |
| Page descriptions | Posted receipts, bills of materials, weighted-average cost, stock ledger, drops, settlement, append-only | Plain sentences; see each list page |
| A sale page | (none) | Print bill: a clean bill to print or save as PDF |
| Bottle counts (plan, made, sale, return, load, adjustment) | Decimal places error | Enter a whole number, without decimals. |
| An approved order to supplier | (none) | Print order: a clean order for the supplier to print or save as PDF |
| A money received page | (none) | Print receipt |
| A return page | (none) | Print credit note |
| A payment to supplier page | (none) | Print payment slip |
| Users | (none) | Extra access: No extra access / View only / View and add new / View, add and edit (the last is "View and edit" where there is nothing to add) |

| A customer order | Draft, then Confirm order | A new order is saved as Confirmed. It can still be edited until it is on a load. (A person who may add orders but not change them leaves it as Draft, with Confirm order for someone who may.) |
| A customer order | (Add pre-booked order, found on the load) | Put on a load: a button on the order that asks "Salesman load" (Choose a load) |
| Delivery, return and check-in buttons | Post delivery / Post return / Post check-in / Post | Save delivery / Save return / Save count / Save |
| Messages about a planned delivery | drop, planned drop, posted | delivery, planned delivery, saved |
| Customer orders and sales | Channel (box, column and line) | Not asked or shown: an order with a salesman is a salesman order (the Sales report can still group by it, shown as "Counter or salesman") |
| A return | Credit goes to that sale only; the rest is applied by hand | Credit goes to that sale, then by itself to the customer's oldest unpaid sales |
| Salesman load | Accept load and start route (a step before any delivery) | Not needed: the salesman's first delivery starts the route. "Accept load" stays for one who wants to confirm first |
| Salesman load | Check in returned stock, then Settle cash (two screens) | End of day: one screen for someone who may do both. Those who may do only one keep the old button |
| Selling | (none) | Start selling: the first page of Selling for a person who may make a sale, with Sell now / Book an order / Today's route |

Accountant screens under "For accountant" keep their accounting words.


## Empty bottles and the sale screen

Section "Empty bottles": "Pending bottles", "Bottles with customers", "Bottles in and out". Buttons "Receive" and "Receive empties"; columns "Given", "Came back", "Still out". Selling tabs: "Sell", "Bills and orders", "Customer accounts". The sale asks "Payment": "Paid in full", "On credit (udhaar)", "Paid a part"; the rest is under "More".

## Choosing dates

Every report and dated list has the same buttons: **All dates** (lists only), **1 day** (today), **7 days**, **30 days** (both count today), **This month**, **Last month** and **Custom** (the **From** and **To** boxes). "Custom", not "Date range". The Staff cost report goes by salary month, so it offers only This month, Last month and Custom. Trial balance, Balance sheet and the "who owes" reports are as of one day, so they have no range.

## Easier menu names (17 December 2026)

The owner found these hard to understand. These names replace the ones in the tables above.

| Was | Now |
|---|---|
| Orders to suppliers | Order material |
| Stock received (screen) | Material that arrived |
| Payments to suppliers | Pay supplier |
| Bottles made (screen) | Make bottles |
| Recipes | What goes in a bottle |
| Quality checks | Water tests |
| Material stock | Material in godown |
| Stock in and out | Stock history |

## Buying (17 December 2026)

Buying has three tabs: **Order material** (open orders only), **History** (every order, with "Arrived on") and **Pay supplier**. A new order's main button is **Place order** for someone who may approve (it saves and approves); **Save as draft** beside it. An approved order's row has **Receive**. The receive screen starts with the ordered quantity filled in; its button is **Receive stock**. "Material that arrived" is now only the list behind the Home card. A part-received order has **Close order, the rest will not come**, which asks why; its status is then **Closed**.

## Inventory (17 December 2026)

The section and its page are both **Inventory** (they were called Ready bottles for a short time). The page has **Make bottles** as its main button, then **Add bottles** (for filled bottles not saved under Make bottles) and **Remove bottles**. The reasons for adding read **Filled before we started using the system** and **Counting found more bottles**; the cost field is **Cost of one bottle (PKR)**.

Figures and reports keep **Bottles made** (how many were filled), and buttons such as **Receive stock** and **Mark bottles made** are unchanged.

## Products (18 December 2026)

The Products list shows **Sizes and retail rate** (for example "1 L: PKR 60.00, 19 L: PKR 250.00"; "no rate yet" when none is set) instead of a count. The four pages that are set up once sit under a **More** button: **Categories**, **Units**, **Convert units** (was Unit conversions) and **Returnable bottles** (was Container types).

## Suppliers (18 December 2026)

- The supplier page has a **More contacts** section: other people to call, each with name, role, phone and email. Button: "Add another contact".
- The main contact (Contact person, Phone) stays on the supplier. The supplier list search also finds a supplier by a contact's name or phone.
