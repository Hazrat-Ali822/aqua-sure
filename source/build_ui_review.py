"""Builds AQUA_SURE_UI_Review.pdf: findings and recommendations from a walk through the ERP screens.

Every finding below was seen in the browser on 10 December 2026, on a copy of the local test
database, at desktop (1366 px) and phone (375 px) widths. Re-run this script after changing the text.
"""

import os

from aqua_pdf import SpecDocument

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "AQUA_SURE_UI_Review.pdf")

NOW_NEW = ["Where", "Now", "Recommended"]
W3 = [0.26, 0.37, 0.37]

d = SpecDocument(OUT, "AQUA SURE Screen Review", "Screen Review")

d.title_page(
    "Screen Review",
    "How to make the business system more consistent and easier to use",
    [
        ("Document", "Screen review and recommendations"),
        ("Version", "1.0 | 10 December 2026"),
        ("Screens checked", "All 43 menu screens, a sale page, New sale and New recipe"),
        ("Screen sizes", "Desktop (1366 px wide) and phone (375 px wide)"),
    ],
    "Nothing is broken: every screen opens and works. The findings are about words that do not match, "
    "forms that are harder to fill than they need to be, and layouts that suffer on small screens.",
)

# ---------------------------------------------------------------- Summary
d.h1("1. Summary")
d.p(
    "The recommendations are listed from most useful to least. Items 1, 2, 4 and 7 are quick, low-risk "
    "changes to words and styles. Items 3, 5 and 6 change how forms and lists are laid out. Item 8 is a "
    "new feature."
)
d.table(
    ["No.", "Recommendation", "Size of the change"],
    [
        ["1", "Finish the plain wording on every screen", "Quick"],
        ["2", "One naming rule for buttons", "Quick"],
        ["3", "Friendlier forms", "Medium"],
        ["4", "One date format everywhere", "Quick"],
        ["5", "Easier lists", "Medium"],
        ["6", "Better phone layout", "Medium"],
        ["7", "Keep dark blue for the website only", "Quick"],
        ["8", "A printable sale for the customer", "New feature"],
    ],
    [0.1, 0.62, 0.28],
)
d.note(
    "Items 1, 2 and 4 change words that the Workflow Test Guide also uses, so the guide should be updated "
    "in the same change."
)

# ---------------------------------------------------------------- 1 Wording
d.h1("2. Finish the plain wording")
d.p(
    "The menu already uses the simple words in docs/plain-wording.md, but many page descriptions, column "
    "names, buttons and \"nothing here\" messages still use the old accounting words. The same thing then "
    "has two names, which is confusing."
)
d.h2("Page descriptions")
d.table(
    NOW_NEW,
    [
        ["Stock received", "Posted receipts. To receive goods, open an approved purchase order.",
         "Stock that arrived. To receive stock, open an approved order to a supplier."],
        ["Recipes", "Versioned bills of materials.", "How much material each product needs."],
        ["Sales", "Posted invoices from counter sales and route drops.",
         "Sales at the counter and by salesmen on their routes."],
        ["Stock in godown", "Current quantity and weighted-average cost by warehouse.",
         "How much of each item is in each godown, and what it cost."],
        ["Stock in and out", "The posted stock ledger. Entries are never edited.",
         "Every time stock came in or went out. Mistakes are fixed by a new entry."],
        ["Deliveries", "Customer visits on salesman loads. Drops are recorded from the load.",
         "Deliveries made by salesmen. Record them from the salesman load."],
        ["Activity log", "Append-only record of sign-ins and sensitive actions.",
         "Who signed in and who did important actions. It cannot be changed."],
    ],
    W3,
)
d.h2("Column names")
d.table(
    NOW_NEW,
    [
        ["Stock received", "Purchase order, Warehouse", "Order to supplier, Godown"],
        ["Stock in godown", "Warehouse", "Godown"],
        ["Bottles made", "Batch", "Plan number"],
        ["Sales", "Invoice", "Sale number"],
        ["Deliveries", "Drop", "Delivery number"],
        ["Prices", "Variant", "Size"],
        ["Products", "Active variants", "Sizes in use"],
        ["A sale page", "Route drop, Posted by", "Delivery, Saved by"],
    ],
    W3,
)
d.h2("\"Nothing here\" messages")
d.table(
    NOW_NEW,
    [
        ["Customer orders", "No sales orders found.", "No customer orders yet."],
        ["Deliveries", "No drops found.", "No deliveries yet."],
        ["Salaries", "No payroll periods found.", "No salaries yet."],
        ["Salary setup", "No salary structure lines found.", "No salary set up yet."],
        ["Salesman shortages", "No employee shortages found.", "No salesman shortages yet."],
        ["Quality checks", "No quality parameters found.", "No quality checks yet."],
        ["Payments to suppliers", "No supplier payments found.", "No payments to suppliers yet."],
    ],
    W3,
)
d.h2("Buttons that use a different name from the menu")
d.table(
    NOW_NEW,
    [
        ["Stock in godown", "Stock movements", "Stock in and out"],
        ["A sale page", "Record payment", "Money received"],
        ["Salaries", "Open payroll period", "New month of salaries"],
        ["Bottles with customers", "Container ledger", "Bottles in and out"],
    ],
    W3,
)

# ---------------------------------------------------------------- 2 Buttons
d.h1("3. One naming rule for buttons")
d.p("The same kind of action has several names today:")
d.bullets([
    "New customer, New sale, New recipe",
    "Record expense, Record adjustment",
    "Add salary line",
    "Pay supplier, Pay advance, Post manual journal",
])
d.p("Recommended rule:")
d.bullets([
    "A button that makes a new record always starts with New, for example New expense, New salary line, "
    "New payment to supplier.",
    "A button that acts on a record that already exists uses a plain verb: Approve, Pay, Receive stock, "
    "Mark bottles made.",
])

# ---------------------------------------------------------------- 3 Forms
d.h1("4. Friendlier forms")
d.table(
    ["Problem", "Recommended"],
    [
        ["Dropdowns start with a row of dashes (---------).",
         "Say what to do: Choose a customer, Choose a product, Choose a godown."],
        ["New sale shows four large empty item boxes, and no price or total while you type.",
         "Compact item rows, an Add another item button, and the price, line total and sale total shown "
         "as you type."],
        ["New recipe shows a Delete tick box on rows that are not saved yet.",
         "Show Delete only on rows that were saved before."],
        ["Quantity boxes step by 0.001 and allow decimals even for items counted in pieces, such as bottles "
         "and caps.", "Whole numbers only for items counted in pieces; decimals only for items weighed or "
         "measured, such as kg or litres."],
        ["New sale says \"Posting takes the goods out of stock\". Posting is an accounting word.",
         "Saving the sale takes the bottles out of stock."],
    ],
    [0.5, 0.5],
)

# ---------------------------------------------------------------- 4 Dates
d.h1("5. One date format everywhere")
d.p("The same date is shown in three different ways:")
d.table(
    ["Where", "How the date looks now"],
    [
        ["Home page heading", "Thursday, 10 December 2026"],
        ["Tables and page descriptions", "2026-12-08"],
        ["Date boxes in forms", "12/10/2026 (month first, set by the browser)"],
    ],
    [0.5, 0.5],
)
d.p(
    "Recommended: show 10 Dec 2026 in tables, pages and descriptions. Date boxes follow the computer's "
    "language setting; setting Windows to English (Pakistan) or English (United Kingdom) shows day first."
)

# ---------------------------------------------------------------- 5 Lists
d.h1("6. Easier lists")
d.bullets([
    "Make the whole row clickable. Today only the small Open link at the far right opens a record, and on "
    "narrower screens that link scrolls out of view.",
    "Keep amounts, numbers and dates on one line. In narrow tables PKR 9,000.00, SI-000001 and 2026-12-08 "
    "break onto two lines.",
    "Products has five buttons at the top (Categories, Units, Unit conversions, Container types, New "
    "product). Keep New product and move the four setup buttons into a small More menu.",
    "Website messages shows its filter beside the page title; every other list shows it under the title. "
    "Use the same place.",
])

# ---------------------------------------------------------------- 6 Phone
d.h1("7. Better phone layout")
d.p("This matters most for salesmen, who use the system on their phones on the route.")
d.bullets([
    "Your name, Change password and Sign out take two lines at the top of every page. Move them into the "
    "Menu on phones.",
    "Filters stack into a tall column above the list, so the list starts below the first screen. Put them "
    "behind one Filters button on phones.",
    "Tables scroll sideways, so most columns are hidden. On phones, show each row as a small card with "
    "the most important fields.",
])

# ---------------------------------------------------------------- 7 Brand
d.h1("8. Keep dark blue for the website only")
d.p(
    "The brand rule keeps dark blue (Deep Ocean) for the website hero and footer. The quick-action buttons "
    "on the Home page of the business system are dark blue. Use the normal Aqua button colour there, the "
    "same as the other main buttons in the system."
)

# ---------------------------------------------------------------- 8 Print
d.h1("9. A printable sale for the customer")
d.p(
    "A sale page has no Print button. A clean print view of the sale, with the business name, the customer, "
    "the items, the total, what was paid and what is still due, would let you hand or send a bill to the "
    "customer. It can also be saved as a PDF from the browser's print window."
)

# ---------------------------------------------------------------- Next
d.h1("10. Suggested order of work")
d.table(
    ["Step", "Work", "Why in this order"],
    [
        ["1", "Wording, button names, dates and the Home button colour (items 1, 2, 4, 7)",
         "Quick and low-risk; the test guide is updated in the same change."],
        ["2", "Forms (item 3)", "Saves the most time on daily data entry."],
        ["3", "Lists and phone layout (items 5, 6)", "Needs the most layout work."],
        ["4", "Printable sale (item 8)", "New feature."],
    ],
    [0.1, 0.5, 0.4],
)

d.build()
print(OUT)
