"""Role definitions (SRS section 4) and the permissions each role receives.

Roles are Django groups. This mapping is the single source of truth: ``manage.py sync_roles``
creates the groups and replaces their permissions with exactly what is listed here. Each new
module adds its permissions to the relevant roles in the same change that introduces the module.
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

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    OWNER_ADMIN: (
        "accounts.view_user",
        "accounts.add_user",
        "accounts.change_user",
        "auth.view_group",
        "audit.view_auditevent",
        "website.view_enquiry",
        "website.change_enquiry",
    ),
    PRODUCTION_SUPERVISOR: (),
    STOREKEEPER: (),
    PURCHASING_OFFICER: (),
    # Website enquiries are sales leads.
    SALES_OFFICER: ("website.view_enquiry", "website.change_enquiry"),
    SALESMAN: (),
    DRIVER: (),
    ACCOUNTANT: (),
    HR_PAYROLL: (),
    AUDITOR: ("audit.view_auditevent", "website.view_enquiry"),
}
