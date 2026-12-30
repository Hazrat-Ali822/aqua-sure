"""The ERP menu: sections down the left, and the pages of the open section as tabs along the top.

One list feeds the sidebar, the tabs and the list of pages saved for offline use, so a page cannot be in
one place and missing from another. A page is shown only to a user who may open it; a section with no
page left for that user is not shown at all.
"""

from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class Page:
    label: str
    url_name: str
    # "app.codename"; a bare app name means any permission of that app; empty means every signed-in user.
    permission: str = ""
    # The nav_key its views set, or (for pages whose views set none) the URL namespace they live in.
    key: str = ""
    namespace: str = ""
    # "waiting": the label carries the count of entries waiting to be sent (filled in by script).
    badge: str = ""
    # Pages of a section that name the same tab share it; a second row under the tabs lists them.
    tab: str = ""


@dataclass(frozen=True)
class Section:
    label: str
    icon: str
    pages: tuple[Page, ...]


BILLS = "Bills and orders"
ACCOUNTS = "Customer accounts"
STAFF_PAY = "Staff pay"
HELD_BOTTLES = "Bottles with customers"

SECTIONS = (
    Section("Home", "grid", (Page("Home", "dashboard:home", namespace="dashboard"),)),
    Section(
        "Waiting to send",
        "clock",
        (Page("Waiting to send", "offline:waiting", key="waiting", badge="waiting"),),
    ),
    Section(
        "Buying",
        "inbox",
        (
            Page(
                "Order material",
                "purchases:purchase_list",
                "purchases.view_purchaseorder",
                "purchase_orders",
            ),
            Page(
                "History",
                "purchases:purchase_history",
                "purchases.view_purchaseorder",
                "purchase_history",
            ),
            Page(
                "Pay supplier",
                "payments:supplier_payment_list",
                "payments.view_supplierpayment",
                "supplier_payments",
            ),
        ),
    ),
    Section(
        "Making",
        "flask",
        (
            Page("Make bottles", "production:batch_list", "production.view_productionbatch", "batches"),
            Page("What goes in a bottle", "production:recipe_list", "production.view_recipe", "recipes"),
            Page("Water tests", "production:parameter_list", "production.view_qualityparameter", "quality"),
        ),
    ),
    Section(
        "Stock",
        "layers",
        (
            Page(
                "Material in godown",
                "inventory:material_stock_list",
                "inventory.view_stockbalance",
                "material_stock",
            ),
            Page("Stock history", "inventory:movement_list", "inventory.view_stockmovement", "movements"),
        ),
    ),
    Section(
        "Inventory",
        "inbox",
        (
            Page(
                "Inventory",
                "inventory:bottle_stock_list",
                "inventory.view_stockbalance",
                "bottle_stock",
            ),
        ),
    ),
    Section(
        "Selling",
        "tag",
        (
            Page("Sell", "sales:home", "sales.add_salesinvoice", "sales_home"),
            Page("Sales", "sales:invoice_list", "sales.view_salesinvoice", "invoices", tab=BILLS),
            Page("Customer orders", "sales:order_list", "sales.view_salesorder", "sales_orders", tab=BILLS),
            Page("Returns", "sales:return_list", "sales.view_salesreturn", "returns", tab=BILLS),
            Page(
                "Customer balances",
                "payments:account_list",
                "payments.view_customerpayment",
                "accounts",
                tab=ACCOUNTS,
            ),
            Page(
                "Money received",
                "payments:payment_list",
                "payments.view_customerpayment",
                "payments",
                tab=ACCOUNTS,
            ),
        ),
    ),
    Section(
        "Empty bottles",
        "layers",
        (
            Page(
                "Pending bottles",
                "containers:pending_list",
                "containers.view_containertransaction",
                "empties_pending",
            ),
            Page(
                "Bottles with customers",
                "containers:holding_list",
                "containers.view_customercontainerbalance",
                "containers",
                tab=HELD_BOTTLES,
            ),
            Page(
                "Bottles in and out",
                "containers:transaction_list",
                "containers.view_containertransaction",
                "container_history",
                tab=HELD_BOTTLES,
            ),
        ),
    ),
    Section(
        "Delivery",
        "truck",
        (
            Page("Salesman loads", "route_sales:load_list", "route_sales.view_salesmanload", "loads"),
            Page("Deliveries", "route_sales:drop_list", "route_sales.view_delivery", "drops"),
            Page(
                "Salesman shortages",
                "route_sales:shortage_list",
                "route_sales.view_employeeshortage",
                "shortages",
            ),
        ),
    ),
    Section(
        "Expenses and salary",
        "calendar",
        (
            Page("Expenses", "expenses:expense_list", "expenses.view_expense", "expenses"),
            Page("Salaries", "payroll:period_list", "payroll.view_payrollperiod", "payroll", tab=STAFF_PAY),
            Page(
                "Salary setup",
                "payroll:structure_list",
                "payroll.view_salarystructureline",
                "salary",
                tab=STAFF_PAY,
            ),
            Page("Advances", "payroll:advance_list", "payroll.view_salaryadvance", "advances", tab=STAFF_PAY),
            Page(
                "Commission",
                "commission:calculation_list",
                "commission.view_commissioncalculation",
                "commission",
                tab=STAFF_PAY,
            ),
        ),
    ),
    Section(
        "Profit and production",
        "award",
        (
            Page(
                "Profit and production",
                "reports:profit_production",
                "accounting.view_financial_reports",
                "profit_production",
            ),
        ),
    ),
    Section("Reports", "clipboard", (Page("Reports", "reports:index", "reports", "reports"),)),
    Section(
        "Setup",
        "building",
        (
            Page("Products", "catalog:product_list", "catalog.view_product", "products"),
            Page("Prices", "catalog:price_list", "catalog.view_productprice", "prices"),
            Page("Raw materials", "materials:material_list", "materials.view_rawmaterial", "materials"),
            Page("Customers", "customers:customer_list", "customers.view_customer", "customers"),
            Page("Suppliers", "suppliers:supplier_list", "suppliers.view_supplier", "suppliers"),
            Page("Employees", "employees:employee_list", "employees.view_employee", "employees"),
            Page("Vehicles", "delivery:vehicle_list", "delivery.view_vehicle", "vehicles"),
            Page("Godowns", "inventory:warehouse_list", "inventory.view_warehouse", "warehouses"),
            Page("Users", "accounts:user_list", "accounts.view_user", "users"),
        ),
    ),
    Section(
        "For accountant",
        "shield",
        (
            Page("Journal entries", "accounting:journal_list", "accounting.view_journalentry", "journals"),
            Page(
                "Chart of accounts", "accounting:account_list", "accounting.view_account", "chart_of_accounts"
            ),
            Page("Month closing", "accounting:period_list", "accounting.view_accountingperiod", "periods"),
            Page(
                "Trial balance",
                "accounting:trial_balance",
                "accounting.view_financial_reports",
                "trial_balance",
            ),
            Page(
                "Profit and loss",
                "accounting:profit_loss",
                "accounting.view_financial_reports",
                "profit_loss",
            ),
            Page(
                "Balance sheet",
                "accounting:balance_sheet",
                "accounting.view_financial_reports",
                "balance_sheet",
            ),
            Page(
                "Ledger check",
                "accounting:reconciliation",
                "accounting.view_financial_reports",
                "reconciliation",
            ),
            Page("Activity log", "audit:event_list", "audit.view_auditevent", namespace="audit"),
        ),
    ),
    Section(
        "Website messages",
        "mail",
        (
            Page(
                "Website messages",
                "website_staff:enquiry_list",
                "website.view_enquiry",
                namespace="website_staff",
            ),
        ),
    ),
)


def can_open(user, permission: str) -> bool:
    if not permission:
        return True
    if "." not in permission:
        return user.has_module_perms(permission)
    return user.has_perm(permission)


def has_work_pages(user) -> bool:
    """Whether the menu shows this user a page besides Home and Waiting to send (which need no permission)."""
    return any(
        page.permission and can_open(user, page.permission) for section in SECTIONS for page in section.pages
    )


def find_current_page(pages, nav_key: str, namespace: str):
    """The page's own nav_key decides; the namespace is the way in for pages whose views set none."""
    for page in pages:
        if nav_key and page.key == nav_key:
            return page
    for page in pages:
        if namespace and page.namespace == namespace:
            return page
    return None


def build_menu(user, nav_key: str = "", namespace: str = ""):
    """What the menu shows this user on the page whose view sets ``nav_key`` and lives in ``namespace``.

    Returns a dict with:
      sections    the left menu; a section links to the first page the user may open in it;
      tabs        the open section's pages for the top bar (empty unless it has two or more);
      tabs_label  the open section's name;
      pages       every page the user may open, as one string of paths, for saving them offline.
    """
    allowed = []
    for section in SECTIONS:
        pages = [page for page in section.pages if can_open(user, page.permission)]
        if pages:
            allowed.append((section, pages))

    current_page = find_current_page([page for _, pages in allowed for page in pages], nav_key, namespace)

    sections = []
    tabs = []
    subtabs = []
    subtabs_label = ""
    tabs_label = ""
    all_pages = []
    for section, pages in allowed:
        urls = {page: reverse(page.url_name) for page in pages}
        all_pages.extend(urls.values())
        is_current = current_page in pages
        single = len(pages) == 1
        sections.append(
            {
                "label": section.label,
                "icon": section.icon,
                "url": urls[pages[0]],
                "badge": pages[0].badge if single else "",
                # The exact page when the section is one page; otherwise the section the page is in.
                "current": ("page" if single else "true") if is_current else "",
            }
        )
        if is_current and not single:
            tabs_label = section.label
            groups = {}
            for page in pages:
                groups.setdefault(page.tab or page.label, []).append(page)
            for label, group in groups.items():
                # A shared tab is only marked as the section one is in; the exact page is marked below it.
                current = current_page in group
                shared = len(group) > 1
                tabs.append(
                    {
                        "label": label if shared else group[0].label,
                        "url": urls[group[0]],
                        "current": ("true" if shared else "page") if current else "",
                    }
                )
                if current and shared:
                    subtabs_label = label
                    subtabs = [
                        {"label": page.label, "url": urls[page], "current": page == current_page}
                        for page in group
                    ]
    return {
        "sections": sections,
        "tabs": tabs,
        "tabs_label": tabs_label,
        "subtabs": subtabs,
        "subtabs_label": subtabs_label,
        "pages": " ".join(all_pages),
    }
