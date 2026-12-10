"""Builds AQUA_SURE_Change_Report.pdf: what changed in the 10 December 2026 push.

Re-run this script after changing the text.
"""

import os

from aqua_pdf import SpecDocument

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "AQUA_SURE_Change_Report.pdf")

d = SpecDocument(OUT, "AQUA SURE Change Report", "Change Report")

d.title_page(
    "Change Report",
    "What changed in the business system on 10 December 2026",
    [
        ("Document", "Change report for the latest push"),
        ("Version", "1.0 | 10 December 2026"),
        ("Covers", "Menu and navigation fixes, and the screen-review work pushed with them"),
        ("Checks", "479 automated tests pass; code style check is clean"),
    ],
    "The first part lists the navigation fixes made on request. The second part lists the larger "
    "screen-review changes that were pushed in the same update.",
)

d.h1("1. Navigation fixes")
d.table(
    ["What was wrong", "What it does now"],
    [
        ["Opening a menu group at the bottom of the left menu left its links out of sight; you had to scroll.",
         "The menu scrolls by itself so the opened group is fully in view."],
        ["The \"More\" button on list pages was cut off and hid its links.",
         "The \"More\" button is gone. The extra links (for example Categories, Units, Unit conversions and "
         "Container types on Products) show directly in the top bar, in the same style as Change password "
         "and Sign out."],
        ["Pages opened from those links (Categories, Units and so on) had no way back.",
         "Each one shows a back link in the top bar, for example \"\u2190 Products\". The link only shows "
         "when you may open the page it points to."],
        ["Small blue links above page titles (for example \"Reports\" above \"Money to collect\") were "
         "inconsistent with the top bar.",
         "Every one of them was replaced by the same back link in the top bar. The old styling is removed."],
        ["On phones the top bar is hidden.",
         "It now appears on pages that have their own links, and shows just those links."],
    ],
    [0.5, 0.5],
)

d.h2("Pages that now have a back link in the top bar")
d.table(
    ["Page", "Back link goes to"],
    [
        ["Product categories, Units, Unit conversions, Container types", "Products"],
        ["Raw material categories", "Raw materials"],
        ["Expense categories", "Expenses"],
        ["Salary components", "Salary"],
        ["Commission plans", "Commission"],
        ["Plan assignments", "Commission plans"],
        ["Bottles in and out", "Bottles with customers"],
        ["Stock in and out", "Stock"],
        ["Posting rules", "Chart of accounts"],
        ["Supplier balances", "Payments to suppliers"],
        ["Report pages", "Reports"],
        ["Add and edit forms", "Their list"],
        ["Document pages (orders, invoices and so on)", "Their list"],
        ["Posting forms, Complete a batch, Receive purchase, Choose customer, Activity log entry",
         "The page they came from"],
    ],
    [0.62, 0.38],
)

d.h1("2. Screen-review changes pushed in the same update")
d.bullets(
    [
        "Water theme: light ice background, wave on the sidebar and page headers, aqua accents. Dark blue "
        "stays on the website hero and footer.",
        "Plain wording in page descriptions, column names, buttons and empty messages "
        "(see docs/plain-wording.md).",
        "One date format everywhere, for example 8 Dec 2026.",
        "Friendlier forms: dropdowns start with \"Choose a ...\", whole-number steps, quantities limited to "
        "the decimals their unit allows, \"Add another ...\" rows, and prices with the total shown on New sale.",
        "Easier lists: the whole row opens the record; filters apply on their own.",
        "Phone layout: account links in the menu, a Filters button, and list rows shown as cards.",
        "Printable bill: \"Print bill\" on a sale page.",
        "Show password tick box on Sign in and Change password.",
    ]
)

d.h1("3. Updating the test site")
d.p("There is no new setting and no new command. On PythonAnywhere run the usual update, then click Reload:")
d.code(
    "cd ~/aqua-sure && git pull\n"
    "cd aquasure && workon aquasure\n"
    "pip install -r requirements.txt\n"
    "python manage.py migrate\n"
    "python manage.py sync_roles\n"
    "python manage.py collectstatic --noinput"
)
d.note("After the update, reload each page with Ctrl+F5 so the browser does not keep the old styles and script.")

d.build()
print(OUT)
