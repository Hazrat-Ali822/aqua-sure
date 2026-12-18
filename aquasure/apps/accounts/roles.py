"""Role definitions (SRS section 4) and the permissions each role receives.

Roles are Django groups. This mapping is the single source of truth: ``manage.py sync_roles``
creates the groups and replaces their permissions with exactly what is listed here. Each new
module adds its permissions to the relevant roles in the same change that introduces the module.

Master data is never deleted (records are deactivated), so no role receives delete permissions.

The owner can also give one person extra access, area by area, from Setup > Users. The areas and what
each level gives are at the end of this file (``ACCESS_AREAS``).
"""

from dataclasses import dataclass

OWNER_ADMIN = "Owner / System Admin"
PRODUCTION_SUPERVISOR = "Production Supervisor"
STOREKEEPER = "Storekeeper"
PURCHASING_OFFICER = "Purchasing Officer"
SALES_OFFICER = "Sales Officer"
SALESMAN = "Salesman"
DRIVER = "Driver / Delivery Staff"
ACCOUNTANT = "Accountant"
HR_PAYROLL = "HR / Payroll Officer"
AUDITOR = "Auditor / Read-only"

# Master-data groups, as "app_label.model_name".
CATALOG = (
    "catalog.unit",
    "catalog.unitconversion",
    "catalog.productcategory",
    "catalog.product",
    "catalog.productvariant",
    "catalog.containertype",
)
PRICES = ("catalog.productprice",)
MATERIALS = ("materials.rawmaterialcategory", "materials.rawmaterial")
SUPPLIERS = ("suppliers.supplier", "suppliers.suppliercontact")
CUSTOMERS = ("customers.customer", "customers.customeraddress")
EMPLOYEES = ("employees.employee",)
VEHICLES = ("delivery.vehicle",)
WAREHOUSES = ("inventory.warehouse",)
ALL_MASTER_DATA = CATALOG + PRICES + MATERIALS + SUPPLIERS + CUSTOMERS + EMPLOYEES + VEHICLES + WAREHOUSES


def _permissions(actions: tuple[str, ...], models: tuple[str, ...]) -> tuple[str, ...]:
    result = []
    for model in models:
        app_label, model_name = model.split(".")
        result.extend(f"{app_label}.{action}_{model_name}" for action in actions)
    return tuple(result)


def view(*models: str) -> tuple[str, ...]:
    return _permissions(("view",), models)


def manage(*models: str) -> tuple[str, ...]:
    """View, add and change (but not delete)."""
    return _permissions(("view", "add", "change"), models)


# Sprint 3: purchasing, stock ledger and production.
PURCHASE_ORDERS = ("purchases.purchaseorder",)
RECIPES = ("production.recipe",)
BATCHES = ("production.productionbatch",)
QUALITY_PARAMETERS = ("production.qualityparameter",)
VIEW_RECEIPTS = ("purchases.view_purchasereceipt",)
POST_RECEIPTS = ("purchases.add_purchasereceipt",)
VIEW_STOCK = ("inventory.view_stockbalance", "inventory.view_stockmovement")
# Adjustments change stock value directly, so they stay with the owner until a count/approval
# workflow exists.
ADJUST_STOCK = ("inventory.add_stockmovement", "inventory.reverse_stockmovement")

# Sprint 4: sales, customer payments, containers and route sales.
SALES_ORDERS = ("sales.salesorder",)
VIEW_INVOICES = ("sales.view_salesinvoice",)
COUNTER_SALES = ("sales.add_salesinvoice",)
VIEW_RETURNS = ("sales.view_salesreturn",)
POST_RETURNS = ("sales.add_salesreturn",)
VIEW_PAYMENTS = ("payments.view_customerpayment",)
# Recording receipts and applying credits to invoices.
POST_PAYMENTS = ("payments.add_customerpayment",)
VIEW_CONTAINERS = ("containers.view_customercontainerbalance", "containers.view_containertransaction")
ADJUST_CONTAINERS = ("containers.add_containertransaction",)
RECEIVE_EMPTIES = ("containers.receive_empties",)
LOADS = ("route_sales.salesmanload",)
ALL_LOADS = ("route_sales.manage_all_loads",)
ISSUE_LOADS = ("route_sales.issue_salesmanload",)
CHECK_IN_LOADS = ("route_sales.check_in_salesmanload",)
SETTLE_LOADS = ("route_sales.settle_salesmanload",)
VIEW_DROPS = ("route_sales.view_delivery",)
# Crew record drops on their own loads only; the manage-all permission widens that to every load.
RECORD_DROPS = ("route_sales.add_delivery",)
VIEW_SHORTAGES = ("route_sales.view_employeeshortage",)
WAIVE_SHORTAGES = ("route_sales.waive_employeeshortage",)
# What route crew need: their loads and drops, and the invoices and receipts the drops create.
ROUTE_CREW = (*view(*LOADS), *VIEW_DROPS, *RECORD_DROPS, *VIEW_INVOICES, *VIEW_PAYMENTS)
VIEW_ALL_SALES = (
    *view(*SALES_ORDERS, *LOADS),
    *VIEW_INVOICES,
    *VIEW_RETURNS,
    *VIEW_PAYMENTS,
    *VIEW_CONTAINERS,
    *ALL_LOADS,
    *VIEW_DROPS,
    *VIEW_SHORTAGES,
)

# Sprint 5: accounting.
VIEW_ACCOUNTING = (
    "accounting.view_account",
    "accounting.view_postingaccount",
    "accounting.view_journalentry",
    "accounting.view_accountingperiod",
    "accounting.view_financial_reports",
)
MANAGE_ACCOUNTS = ("accounting.add_account", "accounting.change_account")
MANUAL_JOURNALS = ("accounting.add_journalentry", "accounting.reverse_journalentry")
CLOSE_PERIODS = ("accounting.close_accountingperiod",)
# Reopening a closed month changes reported figures, so only the owner may do it (FR-060).
REOPEN_PERIODS = ("accounting.reopen_accountingperiod",)
VIEW_SUPPLIER_PAYMENTS = ("payments.view_supplierpayment",)
PAY_SUPPLIERS = ("payments.add_supplierpayment",)
EXPENSE_RECORDS = ("expenses.expensecategory", "expenses.expense")
APPROVE_EXPENSES = ("expenses.approve_expense", "expenses.pay_expense")
# Payroll data is sensitive: HR prepares it, the owner approves it, the accountant pays it.
SALARY_SETUP = ("payroll.salarycomponent", "payroll.salarystructureline")
PREPARE_PAYROLL = (
    "payroll.view_payrollperiod",
    "payroll.add_payrollperiod",
    "payroll.view_payroll",
    "payroll.add_payroll",
    "payroll.change_payroll",
)
VIEW_PAYROLL = ("payroll.view_payrollperiod", "payroll.view_payroll")
APPROVE_PAYROLL = ("payroll.approve_payroll",)
PAY_PAYROLL = ("payroll.pay_payroll",)
VIEW_ADVANCES = ("payroll.view_salaryadvance",)
PAY_ADVANCES = ("payroll.add_salaryadvance",)
COMMISSION_SETUP = ("commission.commissionplan", "commission.commissionassignment")
VIEW_ALL_COMMISSION = ("commission.view_commissioncalculation", "commission.view_all_commission")
CALCULATE_COMMISSION = (
    *VIEW_ALL_COMMISSION,
    "commission.add_commissioncalculation",
    "commission.change_commissioncalculation",
)
APPROVE_COMMISSION = ("commission.approve_commissioncalculation",)
# A salesman sees their own commission only (SRS role table: commission visibility).
OWN_COMMISSION = ("commission.view_commissioncalculation",)

# Sprint 6: reports (SRS section 9). Route crew get none.
SALES_REPORTS = ("reports.view_sales_report", "reports.view_receivables_report")
PAYABLES_REPORT = ("reports.view_payables_report",)
ROUTE_REPORTS = ("reports.view_route_report",)
PRODUCTION_REPORT = ("reports.view_production_report",)
STOCK_REPORT = ("reports.view_stock_report",)
EXPENSE_REPORT = ("reports.view_expense_report",)
PAYROLL_REPORT = ("reports.view_payroll_report",)
ALL_REPORTS = (
    *SALES_REPORTS,
    *PAYABLES_REPORT,
    *ROUTE_REPORTS,
    *PRODUCTION_REPORT,
    *STOCK_REPORT,
    *EXPENSE_REPORT,
    *PAYROLL_REPORT,
)

_ROLE_PERMISSION_LISTS: dict[str, tuple[str, ...]] = {
    OWNER_ADMIN: (
        "accounts.view_user",
        "accounts.add_user",
        "accounts.change_user",
        "auth.view_group",
        "audit.view_auditevent",
        "website.view_enquiry",
        "website.change_enquiry",
        # Selling prices are set by the owner only.
        *manage(*ALL_MASTER_DATA),
        *manage(*PURCHASE_ORDERS, *RECIPES, *BATCHES, *QUALITY_PARAMETERS),
        "purchases.approve_purchaseorder",
        "production.approve_recipe",
        *VIEW_RECEIPTS,
        *POST_RECEIPTS,
        *VIEW_STOCK,
        *ADJUST_STOCK,
        *VIEW_ALL_SALES,
        *manage(*SALES_ORDERS, *LOADS),
        *COUNTER_SALES,
        *RECEIVE_EMPTIES,
        *POST_RETURNS,
        *POST_PAYMENTS,
        *ADJUST_CONTAINERS,
        *ISSUE_LOADS,
        *CHECK_IN_LOADS,
        *SETTLE_LOADS,
        *RECORD_DROPS,
        *WAIVE_SHORTAGES,
        *VIEW_ACCOUNTING,
        *MANAGE_ACCOUNTS,
        *MANUAL_JOURNALS,
        *CLOSE_PERIODS,
        *REOPEN_PERIODS,
        *VIEW_SUPPLIER_PAYMENTS,
        *PAY_SUPPLIERS,
        *manage(*EXPENSE_RECORDS),
        *APPROVE_EXPENSES,
        *manage(*SALARY_SETUP),
        *PREPARE_PAYROLL,
        *APPROVE_PAYROLL,
        *PAY_PAYROLL,
        *VIEW_ADVANCES,
        *PAY_ADVANCES,
        *manage(*COMMISSION_SETUP),
        *CALCULATE_COMMISSION,
        *APPROVE_COMMISSION,
        *ALL_REPORTS,
    ),
    PRODUCTION_SUPERVISOR: (
        *view(*CATALOG, *MATERIALS, *WAREHOUSES, *QUALITY_PARAMETERS),
        *manage(*RECIPES, *BATCHES),
        *VIEW_STOCK,
        *PRODUCTION_REPORT,
        *STOCK_REPORT,
    ),
    # The storekeeper creates loads, issues and tops up stock, and checks in what comes back.
    STOREKEEPER: (
        *RECEIVE_EMPTIES,
        *view(*CATALOG, *MATERIALS, *WAREHOUSES, *VEHICLES, *PURCHASE_ORDERS, *BATCHES, *SALES_ORDERS),
        *VIEW_RECEIPTS,
        *POST_RECEIPTS,
        *VIEW_STOCK,
        *manage(*LOADS),
        *ALL_LOADS,
        *ISSUE_LOADS,
        *CHECK_IN_LOADS,
        *VIEW_DROPS,
        *VIEW_CONTAINERS,
        *VIEW_SHORTAGES,
        *ROUTE_REPORTS,
        *STOCK_REPORT,
    ),
    PURCHASING_OFFICER: (
        *manage(*SUPPLIERS, *MATERIALS, *PURCHASE_ORDERS),
        *view(*CATALOG),
        *VIEW_RECEIPTS,
        "inventory.view_stockbalance",
        *VIEW_SUPPLIER_PAYMENTS,
        *PAYABLES_REPORT,
        *STOCK_REPORT,
    ),
    # Website enquiries are sales leads.
    # The sales officer takes orders, makes counter sales and plans orders onto loads.
    SALES_OFFICER: (
        "website.view_enquiry",
        "website.change_enquiry",
        *manage(*CUSTOMERS),
        *view(*CATALOG, *PRICES),
        *manage(*SALES_ORDERS, *LOADS),
        *COUNTER_SALES,
        *RECEIVE_EMPTIES,
        *VIEW_INVOICES,
        *VIEW_RETURNS,
        *VIEW_PAYMENTS,
        *VIEW_CONTAINERS,
        *ALL_LOADS,
        *VIEW_DROPS,
        *SALES_REPORTS,
    ),
    SALESMAN: (*view(*CUSTOMERS, *CATALOG, *PRICES), *ROUTE_CREW, *OWN_COMMISSION),
    DRIVER: (*view(*CUSTOMERS, *VEHICLES), *ROUTE_CREW),
    # The accountant (or cashier) records receipts, posts returns and settles route cash.
    ACCOUNTANT: (
        *view(*CUSTOMERS, *SUPPLIERS, *CATALOG, *PRICES, *PURCHASE_ORDERS, *RECIPES, *BATCHES),
        *VIEW_RECEIPTS,
        *VIEW_STOCK,
        *VIEW_ALL_SALES,
        *POST_RETURNS,
        *POST_PAYMENTS,
        *SETTLE_LOADS,
        *VIEW_ACCOUNTING,
        *MANAGE_ACCOUNTS,
        *MANUAL_JOURNALS,
        *CLOSE_PERIODS,
        *VIEW_SUPPLIER_PAYMENTS,
        *PAY_SUPPLIERS,
        *manage(*EXPENSE_RECORDS),
        *APPROVE_EXPENSES,
        *view(*SALARY_SETUP),
        *VIEW_PAYROLL,
        *PAY_PAYROLL,
        *VIEW_ADVANCES,
        *PAY_ADVANCES,
        *view(*COMMISSION_SETUP),
        *VIEW_ALL_COMMISSION,
        *ALL_REPORTS,
    ),
    HR_PAYROLL: (
        *manage(*EMPLOYEES),
        *manage(*SALARY_SETUP),
        *PREPARE_PAYROLL,
        *VIEW_ADVANCES,
        *VIEW_SHORTAGES,
        *manage(*COMMISSION_SETUP),
        *CALCULATE_COMMISSION,
        *PAYROLL_REPORT,
    ),
    AUDITOR: (
        "audit.view_auditevent",
        "website.view_enquiry",
        *view(*ALL_MASTER_DATA, *PURCHASE_ORDERS, *RECIPES, *BATCHES, *QUALITY_PARAMETERS),
        *VIEW_RECEIPTS,
        *VIEW_STOCK,
        *VIEW_ALL_SALES,
        *VIEW_ACCOUNTING,
        *VIEW_SUPPLIER_PAYMENTS,
        *view(*EXPENSE_RECORDS),
        *view(*SALARY_SETUP),
        *VIEW_PAYROLL,
        *VIEW_ADVANCES,
        *view(*COMMISSION_SETUP),
        *VIEW_ALL_COMMISSION,
        *ALL_REPORTS,
    ),
}

# The bundles above overlap (a "manage" bundle includes "view"), so a permission can be listed twice,
# as the owner's "view all sales" and "manage sales orders" both do. Drop repeats and keep the order,
# so the count that sync_roles prints is the number of permissions the role really gets.
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    role: tuple(dict.fromkeys(names)) for role, names in _ROLE_PERMISSION_LISTS.items()
}

# Extra access for one person (Setup > Users). Roles say what a person may do; this lets the owner add to
# that for one person, area by area, without making a new role. An area has up to three levels, and each
# level includes the ones before it:
#   view    open the pages and look
#   add     also make new records
#   change  also edit them, which includes turning them off (nothing in this app is ever deleted)
# What is left out stays with the roles on purpose: the Users screen, selling prices, approving, paying,
# settling, closing or reopening a month, stock adjustments, journals, route loads and the reports.
ACCESS_VIEW = "view"
ACCESS_ADD = "add"
ACCESS_CHANGE = "change"
ACCESS_LEVELS = (ACCESS_VIEW, ACCESS_ADD, ACCESS_CHANGE)


@dataclass(frozen=True)
class Area:
    """One row of the extra-access table: a kind of record or document, and what each level gives."""

    key: str
    label: str
    section: str
    view: tuple[str, ...]
    add: tuple[str, ...] = ()
    change: tuple[str, ...] = ()

    @property
    def levels(self) -> tuple[str, ...]:
        """The levels this area has, lowest first. An area with nothing to add skips that level."""
        return tuple(level for level in ACCESS_LEVELS if getattr(self, level))

    def permissions(self, level: str) -> tuple[str, ...]:
        """Everything the level gives: its own permissions and those of the levels before it."""
        names: list[str] = []
        for step in ACCESS_LEVELS:
            names.extend(getattr(self, step))
            if step == level:
                return tuple(dict.fromkeys(names))
        raise ValueError(f"Unknown access level {level!r}")

    def level_label(self, level: str) -> str:
        if level == ACCESS_VIEW:
            return "View only"
        if level == ACCESS_ADD:
            return "View and add new"
        return "View, add and edit" if self.add else "View and edit"


def _records(key: str, label: str, section: str, *models: str, add: bool = True, change: bool = True) -> Area:
    """An area made of whole kinds of record: view, add and change each give that permission."""
    return Area(
        key,
        label,
        section,
        view(*models),
        _permissions(("add",), models) if add else (),
        _permissions(("change",), models) if change else (),
    )


# In the order of the menu. No permission may belong to two areas (a test checks this), so what the form
# shows for an area is always what that area alone gave.
ACCESS_AREAS: tuple[Area, ...] = (
    _records("purchase_orders", "Order material", "Buying", *PURCHASE_ORDERS),
    Area("receipts", "Receive material", "Buying", view=VIEW_RECEIPTS, add=POST_RECEIPTS),
    _records("batches", "Make bottles", "Making", *BATCHES),
    _records("recipes", "What goes in a bottle", "Making", *RECIPES),
    _records("quality", "Water tests", "Making", *QUALITY_PARAMETERS),
    Area("stock", "Stock and inventory", "Stock", view=VIEW_STOCK),
    _records("sales_orders", "Customer orders", "Selling", *SALES_ORDERS),
    Area("sales", "Sales", "Selling", view=VIEW_INVOICES, add=COUNTER_SALES),
    Area("returns", "Returns", "Selling", view=VIEW_RETURNS, add=POST_RETURNS),
    _records("expenses", "Expenses and types of expense", "Expenses", *EXPENSE_RECORDS),
    _records("products", "Products and sizes", "Setup", *CATALOG),
    Area("prices", "Prices", "Setup", view=view(*PRICES)),
    _records("materials", "Raw materials", "Setup", *MATERIALS),
    _records("customers", "Customers", "Setup", *CUSTOMERS),
    _records("suppliers", "Suppliers", "Setup", *SUPPLIERS),
    _records("employees", "Employees", "Setup", *EMPLOYEES),
    _records("vehicles", "Vehicles", "Setup", *VEHICLES),
    _records("godowns", "Godowns", "Setup", *WAREHOUSES),
    Area(
        "enquiries",
        "Website messages",
        "Website messages",
        view=("website.view_enquiry",),
        change=("website.change_enquiry",),
    ),
)
