"""Role definitions (SRS section 4) and the permissions each role receives.

Roles are Django groups. This mapping is the single source of truth: ``manage.py sync_roles``
creates the groups and replaces their permissions with exactly what is listed here. Each new
module adds its permissions to the relevant roles in the same change that introduces the module.

Master data is never deleted (records are deactivated), so no role receives delete permissions.
"""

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
)
PRICES = ("catalog.productprice",)
MATERIALS = ("materials.rawmaterialcategory", "materials.rawmaterial")
SUPPLIERS = ("suppliers.supplier",)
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

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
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
    ),
    PRODUCTION_SUPERVISOR: (
        *view(*CATALOG, *MATERIALS, *WAREHOUSES, *QUALITY_PARAMETERS),
        *manage(*RECIPES, *BATCHES),
        *VIEW_STOCK,
    ),
    STOREKEEPER: (
        *view(*CATALOG, *MATERIALS, *WAREHOUSES, *VEHICLES, *PURCHASE_ORDERS, *BATCHES),
        *VIEW_RECEIPTS,
        *POST_RECEIPTS,
        *VIEW_STOCK,
    ),
    PURCHASING_OFFICER: (
        *manage(*SUPPLIERS, *MATERIALS, *PURCHASE_ORDERS),
        *view(*CATALOG),
        *VIEW_RECEIPTS,
        "inventory.view_stockbalance",
    ),
    # Website enquiries are sales leads.
    SALES_OFFICER: (
        "website.view_enquiry",
        "website.change_enquiry",
        *manage(*CUSTOMERS),
        *view(*CATALOG, *PRICES),
    ),
    SALESMAN: view(*CUSTOMERS, *CATALOG, *PRICES),
    DRIVER: view(*CUSTOMERS, *VEHICLES),
    ACCOUNTANT: (
        *view(*CUSTOMERS, *SUPPLIERS, *CATALOG, *PRICES, *PURCHASE_ORDERS, *RECIPES, *BATCHES),
        *VIEW_RECEIPTS,
        *VIEW_STOCK,
    ),
    HR_PAYROLL: manage(*EMPLOYEES),
    AUDITOR: (
        "audit.view_auditevent",
        "website.view_enquiry",
        *view(*ALL_MASTER_DATA, *PURCHASE_ORDERS, *RECIPES, *BATCHES, *QUALITY_PARAMETERS),
        *VIEW_RECEIPTS,
        *VIEW_STOCK,
    ),
}
