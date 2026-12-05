# Plain Labels on Daily Forms — Design (short)

Date: 2026-12-05
Follows: `2026-12-02-simple-dashboard-design.md` (which left form labels as a later step).

## Intent

The owner and staff fill in a few forms every day. Several of those forms still
show technical names taken from database fields ("Warehouse", "Planned output",
"Payment mode", "Vehicle location"). Rename them in simple English, using the
words already in `docs/plain-wording.md`.

## Scope

Daily forms only:

| Screen | Form(s) |
| --- | --- |
| Order to supplier | `PurchaseOrderForm`, `PurchaseItemForm` |
| Receive stock | `ReceiptForm` |
| Plan bottles to make | `BatchForm` |
| Mark bottles made | `CompleteBatchForm` |
| New sale | `CounterSaleForm`, `SaleLineForm` |
| Money received | `CustomerChoiceForm`, `PaymentForm` (allocation lines) |
| New expense | `ExpenseForm` |
| Salesman load | `LoadForm` |
| Record delivery | `DropForm` |

Non-goals: model `verbose_name`s, migrations, accountant and Setup forms,
admin, validation rules, field order, list column headers.

## Approaches

| Approach | Trade-off |
| --- | --- |
| **A. Labels and help text in each form (chosen)** | Existing project pattern (`BatchForm`, `PaymentForm`); no migrations; only chosen screens change. Admin and list headers keep old names. |
| B. Change model `verbose_name` | Changes everywhere at once, but creates migrations and spreads to screens outside scope. |
| C. Shared label dictionary | New mechanism for a small change; not needed. |

The user chose A.

## Labels (old → new)

| Form | Field | New label | Help text (new or kept) |
| --- | --- | --- | --- |
| Order to supplier | warehouse | Deliver to godown | — |
| | order_date | Order date | — |
| | expected_date | Expected delivery date | — |
| | raw_material (item) | Material | — |
| | ordered_qty (item) | Quantity | — |
| | unit_price (item) | Price per unit (PKR) | — |
| | discount / tax (item) | Discount (PKR) / Tax (PKR) | — |
| Receive stock | warehouse | Godown | — |
| | received_date | Date received | — |
| | accepted_<line> | `<material>: good quantity` | Goes into stock. |
| | rejected_<line> | `<material>: rejected quantity` | Not taken into stock; stays on the order. |
| Plan bottles to make | warehouse | Godown | Material is taken from this godown, and good bottles go into it. |
| | production_date | Date | — |
| | planned_qty | Bottles to make | — |
| Mark bottles made | actual_qty | Bottles made | All bottles filled, good and bad. |
| | accepted_qty | Good bottles (go to stock) | — |
| | rejected_qty | Bad bottles (kept out of stock) | — |
| | `<parameter> remarks` | `<parameter> notes` | — |
| New sale | warehouse | Sell from godown | — |
| | invoice_date | Sale date | — |
| Money received | allocation `Apply to <invoice>` | `Put towards bill <invoice>` | — |
| New expense | category | Type of expense | — |
| | expense_date | Date | — |
| | description | What it was for | — |
| | payee | Paid to | — |
| | amount | Amount (PKR) | — |
| | payment_mode | How it was paid | — |
| | paid_from | Paid from (cash or bank) | kept: "Only for expenses paid now." |
| | load | Salesman load | kept |
| | receipt_reference | Bill or receipt number | — |
| Salesman load | load_date | Date | — |
| | vehicle_location | Vehicle | — |
| | source_warehouse | From godown | — |
| | route_area | Area | — |
| | remarks | Notes | — |

Labels already plain stay as they are (for example "Paid by", "Amount (PKR)",
"Received by", "Payment collected (PKR)", "Product", "Customer").

## Rules

- Change only `label` and `help_text` (via `Meta.labels`/`help_texts` on model
  forms, or the field's `label=` on plain forms). No validation, queryset,
  field-order or behaviour change.
- `makemigrations --check` must report no changes.
- Add the new words to `docs/plain-wording.md` under a "Form labels" section.
- Tests: for each form, assert the new labels render on its page for a user
  who may open it; update any existing assertion of an old label (string only).

## Left to the builder

- Exact test structure.
- Any other label on these same forms that still shows a raw field name: give it
  the plain word from the glossary and list it in the report.
