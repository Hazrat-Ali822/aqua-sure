"""Builds AQUA_SURE_Test_Guide.pdf: a step-by-step guide for testing the whole workflow locally.

Every step and expected figure below was walked through in the browser on a fresh database
on 6 December 2026. Re-run this script after changing the guide text.
"""

import os

from aqua_pdf import SpecDocument

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "AQUA_SURE_Test_Guide.pdf")

FIELD = ["Field", "What to enter"]
W2 = [0.38, 0.62]
CHECK = ["What to check", "You should see"]

d = SpecDocument(OUT, "AQUA SURE Workflow Test Guide", "Workflow Test Guide")

d.title_page(
    "Workflow Test Guide",
    "Step-by-step data entry to test the whole system on your own computer",
    [
        ("Document", "Test guide"),
        ("Version", "1.0 | 6 December 2026"),
        ("Database", "A fresh local SQLite test database"),
        ("Time needed", "About 60 to 90 minutes"),
    ],
    "Every step and every expected figure in this guide was entered and checked in the browser on a fresh "
    "database before this guide was written. If your screen shows a different figure, note the step number "
    "and what you saw.",
)

# ---------------------------------------------------------------- How to use
d.h1("1. How to use this guide")
d.p(
    "This guide takes you through the whole business day in the order it happens: set up the business once, "
    "buy raw material, make bottles, sell them, collect money, pay expenses and suppliers, send a salesman "
    "on a route, and then check that every screen shows the right figures."
)
d.bullets([
    "Do the parts in order. Later steps use the records made in earlier steps.",
    "Type the values exactly as shown. The expected figures depend on them.",
    "Leave every field that is not listed in a table as it is.",
    "After each part, use the \"Check\" table to confirm the result before moving on.",
    "Document numbers such as PO-000001 assume a fresh database. On an older database the numbers will be "
    "higher; that is fine.",
    "Dates default to today. Keep them as they are unless a step says otherwise.",
])

d.h2("The business chain")
d.table(
    ["Step", "Where in the menu", "What happens"],
    [
        ["Set up", "Setup, Making > Recipes", "Godown, units, products, prices, materials, people, recipe."],
        ["Buy", "Buying > Orders to suppliers", "Order material, approve it, receive the stock."],
        ["Make", "Making > Bottles made", "Plan bottles, then mark how many were really made."],
        ["Sell", "Selling > Sales", "Sell bottles; take part of the money now."],
        ["Collect", "Selling > Money received", "Take the rest of the money later."],
        ["Spend", "Expenses and salary > Expenses", "Record a bill, approve it."],
        ["Route", "Delivery > Salesman loads", "Load a vehicle, deliver, check in, settle cash."],
        ["Pay", "Buying > Payments to suppliers", "Pay the supplier."],
        ["Check", "Home, Profit and production, Reports", "See stock, money, profit."],
    ],
    [0.12, 0.34, 0.54],
)

# ---------------------------------------------------------------- Start
d.h1("2. Start the system with a fresh test database")
d.p(
    "Use a separate test database so your figures match this guide and your other local data is not touched. "
    "Open PowerShell and run these commands one by one."
)
d.code(
    r"""
cd D:\aqua-sure\aquasure
$env:DATABASE_URL = "sqlite:///D:/aqua-sure/aquasure/test-guide.sqlite3"
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py createcachetable
..\.venv\Scripts\python.exe manage.py sync_roles
..\.venv\Scripts\python.exe manage.py createsuperuser
..\.venv\Scripts\python.exe manage.py runserver 8001
"""
)
d.bullets([
    "createsuperuser asks for a username (for example owner), an email and a password. The password is not "
    "shown while you type.",
    "Keep the PowerShell window open while you test. Close it (or press Ctrl+C) to stop the system.",
    "Open http://localhost:8001/app/login/ in your browser and sign in with the user you just made.",
    "To come back later, open PowerShell and run only the cd, $env:DATABASE_URL and runserver lines.",
    "To start again from zero, stop the system and delete D:\\aqua-sure\\aquasure\\test-guide.sqlite3, then run "
    "all the commands again.",
])
d.table(
    CHECK,
    [
        ["Home page after sign-in", "Quick action buttons and cards that say \"Nothing yet\"."],
        ["Top right corner", "Your name, Change password and Sign out."],
    ],
    W2,
)

# ---------------------------------------------------------------- Setup
d.h1("3. Part A: Set up the business (once)")
d.p("Open each screen from the menu, press the button named in the heading, fill the fields, then press Save.")

d.h2("A1. Main godown: Setup > Godowns > New godown")
d.table(FIELD, [
    ["Code", "MAIN"],
    ["Name", "Main godown"],
    ["Warehouse type", "Main warehouse"],
    ["Default warehouse", "Ticked"],
], W2)

d.h2("A2. Units: Setup > Products > Units > Add unit (twice)")
d.table(["Field", "First unit", "Second unit"], [
    ["Name", "Piece", "Litre"],
    ["Symbol", "pc", "L"],
    ["Unit type", "Count", "Volume"],
    ["Decimal places", "0", "3"],
], [0.38, 0.31, 0.31])

d.h2("A3. Bottle type for returnable bottles: Setup > Products > Container types > Add container type")
d.table(FIELD, [["Code", "BTL-19"], ["Name", "19 L bottle"]], W2)

d.h2("A4. Product: Setup > Products > Add product")
d.p("The product has sizes (variants). Fill the first size row on this screen and save.")
d.table(FIELD, [
    ["Product code", "WATER"],
    ["Name", "AQUA SURE Water"],
    ["Size row 1: SKU", "AS-19L"],
    ["Capacity value / Capacity unit", "19 / Litre (L)"],
    ["Packaging type", "Dispenser bottle"],
    ["Minimum stock", "100"],
    ["Returnable container", "Ticked"],
    ["Container type", "19 L bottle"],
], W2)
d.p("Then open the product again (Edit) and fill the empty second size row:")
d.table(FIELD, [
    ["SKU", "AS-1500"],
    ["Capacity value / Capacity unit", "1.5 / Litre (L)"],
    ["Packaging type", "Bottle"],
    ["Minimum stock", "200"],
    ["Returnable container", "Not ticked"],
], W2)

d.h2("A5. Prices: Setup > Prices > Add product price (twice)")
d.table(["Field", "First price", "Second price"], [
    ["Product variant", "AQUA SURE Water 19 L (AS-19L)", "AQUA SURE Water 1.5 L (AS-1500)"],
    ["Price type", "Retail", "Retail"],
    ["Unit price", "180", "60"],
    ["Effective from", "The first day of this month", "The first day of this month"],
], [0.3, 0.35, 0.35])

d.h2("A6. Raw materials: Setup > Raw materials > Add raw material (four times)")
d.table(["Material code", "Name", "Unit", "Minimum stock"], [
    ["PRE-19", "Preform 19 L", "Piece (pc)", "50"],
    ["CAP-55", "Cap 55 mm", "Piece (pc)", "100"],
    ["PRE-15", "Preform 1.5 L", "Piece (pc)", "200"],
    ["CAP-28", "Cap 28 mm", "Piece (pc)", "200"],
], [0.22, 0.34, 0.22, 0.22])

d.h2("A7. People: Setup > Employees, Suppliers, Customers")
d.table(["Screen", "Fields"], [
    ["Employees > Add employee", "Employee code EMP-01; Full name Imran Ali; Designation Production supervisor"],
    ["Suppliers > Add supplier", "Supplier code NOOR; Name Al-Noor Packaging; Phone 0300 0000000; "
     "Payment terms (days) 15"],
    ["Customers > Add customer", "Customer code MADINA; Name Madina General Store; Customer type Retailer; "
     "Price list Retail; Credit limit (PKR) 50000; Payment terms (days) 7; Address row: Label Shop, "
     "Address Main Bazaar, Shop 12, City Lahore"],
], [0.3, 0.7])

d.h2("A8. Recipe: Making > Recipes > Add recipe, then Approve")
d.p("The recipe says how much material 100 bottles need. Wastage is the extra allowed for breakage.")
d.table(FIELD, [
    ["Product variant", "AQUA SURE Water 19 L (AS-19L)"],
    ["Recipe code", "STD-19L"],
    ["Output quantity", "100"],
    ["Effective from", "The first day of this month"],
    ["Material row 1", "Preform 19 L; Quantity required 100; Wastage percent 1"],
    ["Material row 2", "Cap 55 mm; Quantity required 100; Wastage percent 2"],
    ["Material row 3", "Leave empty"],
], W2)
d.p("Press Save, then press Approve on the recipe page.")
d.table(CHECK, [
    ["Recipe page heading", "STD-19L v1 (AS-19L) Approved"],
    ["Setup lists", "1 godown, 2 units, 1 product with 2 sizes, 2 prices, 4 raw materials, 1 employee, "
     "1 supplier, 1 customer."],
], W2)

# ---------------------------------------------------------------- Buy
d.h1("4. Part B: Buy raw material")
d.h2("B1. Order: Buying > Orders to suppliers > New order to supplier")
d.table(FIELD, [
    ["Supplier", "Al-Noor Packaging (NOOR)"],
    ["Deliver to godown", "Main godown (already chosen)"],
    ["Material row 1", "Preform 19 L; Quantity 500; Price per unit (PKR) 95"],
    ["Material row 2", "Cap 55 mm; Quantity 500; Price per unit (PKR) 6"],
], W2)
d.p("Press Save. On the order page press Approve.")
d.table(CHECK, [
    ["Order page after saving", "PO-000001, status Draft, Total PKR 50,500.00"],
    ["After Approve", "Message \"Purchase order PO-000001 approved.\" and a Receive stock button."],
], W2)

d.h2("B2. Receive the stock: press Receive stock on the order")
d.p("Godown and Date received are already filled. Ten preforms arrived broken, so reject them.")
d.table(["Material", "Good quantity", "Rejected quantity"], [
    ["Preform 19 L", "490", "10"],
    ["Cap 55 mm", "500", "leave empty"],
], [0.4, 0.3, 0.3])
d.p("Press Save stock received.")
d.table(CHECK, [
    ["Message", "Stock received and added to the godown (GRN-000001)."],
    ["Stock received page", "Good 490 and 500; Rejected 10; Cost each PKR 95.00 and PKR 6.00"],
    ["Stock > Stock in godown", "Preform 19 L 490, Cap 55 mm 500"],
    ["Home > Today > Stock received", "1 delivery: Cap 55 mm 500 pc, Preform 19 L 490 pc"],
], W2)

# ---------------------------------------------------------------- Make
d.h1("5. Part C: Make bottles")
d.h2("C1. See what can be made: Making > Bottles made > Plan bottles to make")
d.table(CHECK, [
    ["What you can make now", "AQUA SURE Water 19 L: 485 bottles, runs out first: Preform 19 L. "
     "AQUA SURE Water 1.5 L: No recipe yet."],
], W2)
d.p("Why 485: each bottle needs 1.01 preforms (1 plus 1 percent wastage); 490 / 1.01 = 485.")

d.h2("C2. Try to plan too many (warning test)")
d.table(FIELD, [
    ["Product", "AQUA SURE Water 19 L (AS-19L)"],
    ["Bottles to make", "500"],
    ["Supervisor", "Imran Ali (EMP-01)"],
], W2)
d.table(CHECK, [
    ["After Save", "Nothing is saved. Warning: \"Only 485 bottles can be made with the material in this godown "
     "(Preform 19 L runs out first). Tick the box to plan anyway.\" and a Plan anyway box."],
], W2)

d.h2("C3. Plan 480 bottles")
d.p("Change Bottles to make to 480 and press Save (do not tick Plan anyway).")
d.table(CHECK, [
    ["Message", "Plan PB-000001 saved."],
    ["Materials table", "Preform 19 L should use 484.8, available 490, OK; Cap 55 mm should use 489.6, "
     "available 500, OK"],
], W2)

d.h2("C4. Mark bottles made: press Mark bottles made")
d.p("Only 470 bottles were filled because a machine stopped; 5 of them leaked.")
d.table(FIELD, [
    ["Bottles made", "470"],
    ["Good bottles (go to stock)", "465"],
    ["Bad bottles (kept out of stock)", "5"],
    ["Why fewer?", "Machine breakdown"],
    ["Note", "Filling machine stopped for 30 minutes"],
    ["Preform 19 L used", "475"],
    ["Cap 55 mm used", "476"],
], W2)
d.p("Try first without choosing Why fewer?: the page says \"Choose why fewer bottles were made.\" and saves "
    "nothing. Then choose the reason and press Mark bottles made.")
d.table(CHECK, [
    ["Message", "Bottles saved and added to stock (PB-000001)."],
    ["Batch page", "Should make 480, Made 470, Why fewer? Machine breakdown, Good 465, Bad 5"],
    ["Material cost", "PKR 47,981.00 (475 x 95 + 476 x 6)"],
    ["Cost per good bottle", "PKR 103.18 (47,981 / 465)"],
    ["Stock in godown", "19 L bottles 465; Preform 19 L 15; Cap 55 mm 24"],
], W2)

# ---------------------------------------------------------------- Sell
d.h1("6. Part D: Sell and collect money")
d.h2("D1. Sale: Selling > Sales > New sale")
d.table(FIELD, [
    ["Customer", "Madina General Store (MADINA)"],
    ["Sell from godown / Sale date", "Already filled"],
    ["Amount received now (PKR)", "10000"],
    ["Paid by", "Cash"],
    ["Product row 1", "AQUA SURE Water 19 L (AS-19L); Quantity 100"],
], W2)
d.table(CHECK, [
    ["Message", "Sale saved (SI-000001)."],
    ["Sale page", "Total PKR 18,000.00; Paid or credited PKR 10,000.00; Balance due PKR 8,000.00; "
     "status Partly paid"],
    ["Cost of these bottles", "PKR 10,318.49 (100 bottles at the average cost)"],
], W2)

d.h2("D2. Money received later: Selling > Money received > New money received")
d.p("Choose the customer Madina General Store and press Continue. Then fill:")
d.table(FIELD, [
    ["Amount (PKR)", "5000"],
    ["Paid by", "Cash"],
    ["Put towards bill SI-000001", "5000"],
], W2)
d.table(CHECK, [
    ["Message", "Payment RCT-000002 recorded."],
    ["Selling > Customer balances", "Madina General Store balance PKR 3,000.00"],
], W2)

# ---------------------------------------------------------------- Expense
d.h1("7. Part E: Record an expense")
d.h2("E1. Expense type (once): Expenses and salary > Expenses > Expense categories > Add")
d.table(FIELD, [
    ["Code", "POWER"],
    ["Name", "Electricity bill"],
    ["Expense account", "6400 Electricity and utilities"],
    ["Can be paid from route cash", "Not ticked"],
], W2)
d.h2("E2. The bill: Expenses and salary > Expenses > Record expense")
d.table(FIELD, [
    ["Type of expense", "Electricity bill"],
    ["What it was for", "Plant electricity for November"],
    ["Paid to", "Electricity company"],
    ["Amount (PKR)", "12000"],
    ["How it was paid", "Paid now"],
    ["Paid from (cash or bank)", "1100 Cash in hand"],
    ["Bill or receipt number", "BILL-1123"],
], W2)
d.table(CHECK, [
    ["Expense page", "EXP-000001, status Draft"],
    ["Home > Needs attention", "Expenses waiting for approval: 1"],
], W2)
d.p("Open the expense and press Approve.")
d.table(CHECK, [["Expense page", "Status Approved, paid"]], W2)

# ---------------------------------------------------------------- Check
d.h1("8. Part F: Check the figures")
d.h2("F1. Home page")
d.table(CHECK, [
    ["Today > Bottles made", "470 made of 480 planned, 5 rejected; 10 fewer than planned"],
    ["Today > Sales", "PKR 18,000.00; 19 L 100 units"],
    ["Today > Money received", "PKR 15,000.00 (10,000 at the sale + 5,000 later)"],
    ["Money to collect", "PKR 3,000.00"],
    ["Loss this month", "PKR 4,318.49 (18,000 - 10,318.49 - 12,000)"],
    ["Stock in godown", "19 L 365 units; Cap 55 mm 24 pc Below minimum; Preform 19 L 15 pc Below minimum"],
], W2)
d.h2("F2. Profit and production (menu, above Reports)")
d.table(CHECK, [
    ["Money from sales", "PKR 18,000.00"],
    ["Cost of bottles sold", "PKR 10,318.49"],
    ["Other costs", "Electricity and utilities PKR 12,000.00"],
    ["Loss", "PKR 4,318.49"],
    ["Bottles made this month", "Should make 480, Made 470, Good 465, Bad 5, Why fewer? Machine breakdown: "
     "Filling machine stopped for 30 minutes, Material cost PKR 47,981.00, Cost per good bottle PKR 103.18"],
    ["Bottles sold this month", "19 L: 100 sold, PKR 18,000.00, cost PKR 10,318.49, earned PKR 7,681.51"],
], W2)
d.note(
    "A loss is expected here: only 100 of the 465 bottles made have been sold, but the whole electricity "
    "bill falls in this month."
)

# ---------------------------------------------------------------- Route
d.h1("9. Part G: Salesman route")
d.p("A salesman takes bottles on a vehicle, delivers to customers, brings back what is left and hands over "
    "the cash. The salesman needs a sign-in of his own to accept the load.")

d.h2("G1. Vehicle and its stock place")
d.table(["Screen", "Fields"], [
    ["Setup > Vehicles > Add vehicle", "Registration number LEB-1234; Vehicle type Pickup"],
    ["Setup > Godowns > New godown", "Code VAN-1; Name Pickup LEB-1234; Warehouse type Vehicle stock; "
     "Vehicle LEB-1234 (Pickup); Default warehouse NOT ticked"],
    ["Setup > Employees > Add employee", "Employee code EMP-02; Full name Bilal Ahmed; Designation Salesman"],
], [0.32, 0.68])

d.h2("G2. Sign-in for the salesman: Other > Users and settings")
d.bullets([
    "Under Users press Add. Username bilal; choose a password and type it twice; press Save and continue "
    "editing.",
    "On the next page, in Groups, click Salesman in the Available groups box, press the right arrow so it "
    "moves to Chosen groups, then press Save.",
    "Back in the app: Setup > Employees > Bilal Ahmed > Edit; Sign-in account: bilal; Save.",
])

d.h2("G3. Load the vehicle (as owner): Delivery > Salesman loads > Add salesman load")
d.table(FIELD, [
    ["Salesman", "Bilal Ahmed (EMP-02)"],
    ["Vehicle", "Pickup LEB-1234 (VAN-1)"],
    ["From godown", "Main godown (already chosen)"],
    ["Area", "Model Town"],
], W2)
d.p("Press Save, then Issue stock: Issue AQUA SURE Water 19 L = 50, press Issue stock.")
d.table(CHECK, [["Load page", "LD-000001, status Issued, awaiting salesman"]], W2)

d.h2("G4. Accept and deliver (as the salesman)")
d.bullets([
    "Sign out. Sign in as bilal. The menu shows Sales, Money received, Customer balances, Salesman loads, "
    "Deliveries, Commission, Products, Prices and Customers.",
    "Open Delivery > Salesman loads > LD-000001 and press Accept load and start route.",
    "Press Record delivery and fill the form below, then press Post delivery.",
])
d.table(FIELD, [
    ["Customer", "Madina General Store (MADINA)"],
    ["Received by", "Shopkeeper"],
    ["Payment collected (PKR)", "5400"],
    ["Paid by", "Cash"],
    ["Delivered AQUA SURE Water 19 L", "30"],
    ["Empties collected: 19 L bottle", "10"],
], W2)
d.table(CHECK, [
    ["Load page after accepting", "Status On route"],
    ["Delivery page", "DL-000001 (Madina General Store) Delivered"],
], W2)

d.h2("G5. Check in what came back (as owner)")
d.p("Sign out and sign in as the owner. Open LD-000001 and press Check in returned stock. One bottle is "
    "missing.")
d.table(FIELD, [
    ["Returned good 19 L", "19"],
    ["Damaged 19 L", "0"],
    ["Short 19 L", "1"],
    ["Empties handed in 19 L bottle", "10"],
    ["Damaged empties / Short empties", "0 / 0"],
], W2)
d.p("The rule: returned good + damaged + short must equal what is left on the vehicle (50 - 30 = 20). "
    "Press Post check-in.")

d.h2("G6. Settle the cash: press Settle cash")
d.table(CHECK, [["Collected on this load", "Cash collected PKR 5,400.00; Cash expected in hand PKR 5,400.00"]],
        W2)
d.p("Cash handed over (PKR) = 5400. Press Settle load.")
d.table(CHECK, [
    ["Load page", "Status Settled"],
    ["Delivery > Salesman shortages", "SH-000001, Bilal Ahmed, Stock, 1, PKR 103.18, Open"],
    ["Home > Needs attention", "Salesman shortages not cleared: 1"],
    ["Home > Stock in godown", "19 L 334 units (365 - 50 + 19)"],
    ["Home > Loss this month", "PKR 2,014.04 (sales 23,400 - cost 13,414.04 - expenses 12,000)"],
    ["Money to collect", "Still PKR 3,000.00 (the delivery was paid in full)"],
], W2)

# ---------------------------------------------------------------- Pay supplier
d.h1("10. Part H: Pay the supplier")
d.p("Buying > Payments to suppliers > Pay supplier.")
d.table(FIELD, [
    ["Supplier", "Al-Noor Packaging (NOOR)"],
    ["Amount (PKR)", "30000"],
    ["Paid from", "1110 Bank"],
    ["Cheque or transaction ID", "TRX-445566"],
], W2)
d.table(CHECK, [
    ["Message", "Supplier payment SP-000001 recorded."],
    ["Reports > Money we owe", "Al-Noor Packaging PKR 19,550.00 (stock received 49,550 - paid 30,000)"],
], W2)

# ---------------------------------------------------------------- Extra
d.h1("11. Extra checks: the system should stop mistakes")
d.table(["Try this", "Expected result"], [
    ["Receive more than is still on order (for example good quantity 1001 on a 1000 order)",
     "Error that says the quantity is more than is still on order; nothing is saved."],
    ["Good bottles + bad bottles not equal to bottles made",
     "\"Good bottles plus bad bottles must equal bottles made.\""],
    ["Why fewer? = Other with no note", "\"Write a short note for Other.\""],
    ["Material used far from normal (for example Cap 55 mm used 200 for 470 bottles)",
     "\"Check the numbers: ...\" warning and a These numbers are correct box; nothing is saved until "
     "ticked."],
    ["Check-in numbers that do not add up to what is left on the vehicle", "An error; nothing is saved."],
    ["Sign in as bilal and open Home", "No money figures are shown to the salesman."],
], [0.5, 0.5])

# ---------------------------------------------------------------- Final figures
d.h1("12. Final figures after all parts")
d.table(["Where", "Expected figure"], [
    ["Stock in godown", "19 L bottles 334; Preform 19 L 15; Cap 55 mm 24"],
    ["Customer balances", "Madina General Store PKR 3,000.00"],
    ["Money we owe", "Al-Noor Packaging PKR 19,550.00"],
    ["Profit and production (this month)", "Sales 23,400.00; Cost of bottles sold 13,414.04; Other costs "
     "12,000.00; Loss 2,014.04"],
    ["Salesman shortages", "1 open shortage of PKR 103.18"],
    ["For accountant > Ledger check", "Every line says ok (the books agree with the records)."],
], [0.38, 0.62])

# ---------------------------------------------------------------- Known issues
d.h1("13. Known wording issues found during testing")
d.p("These do not change any figure, but some screens still use older words. They are listed for a later "
    "clean-up.")
d.bullets([
    "Setup screens use \"Add ...\" headings and \"warehouse\" in some places (for example \"Add warehouse\", "
    "\"Warehouse type\", \"Default warehouse\").",
    "The order screen heading says \"Add purchase order\" while the menu says Orders to suppliers.",
    "Money received starts on a screen headed \"Record payment\" and ends with \"Payment RCT-... recorded.\"",
    "Route screens still say \"drop\" in some messages (\"You can now record drops.\", \"Drop DL-... "
    "posted.\").",
    "Several pages show the status \"Posted\".",
    "On Home, planned material can show three decimals (for example 489.600 planned).",
    "A salesman's Home page says \"Your account has no work areas yet\" even though the menu shows his loads.",
])

d.build()
print(OUT)
