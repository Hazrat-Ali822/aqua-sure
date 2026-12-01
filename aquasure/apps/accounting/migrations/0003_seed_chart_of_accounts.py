"""Seed the starting chart of accounts and the posting rules (ERD sections 7 and 14).

The accountant can rename accounts, add accounts and deactivate unused ones on the chart of
accounts screen. Accounts marked system-controlled are kept by business documents only.
"""

from django.db import migrations

# (code, name, type, sub-ledger, cash account, system-controlled, posting rule key)
CHART = [
    ("1100", "Cash in hand", "asset", "", True, False, "cash_in_hand"),
    ("1110", "Bank", "asset", "", True, False, "bank"),
    ("1120", "Mobile wallet", "asset", "", True, False, "mobile_wallet"),
    ("1130", "Salesman cash in hand", "asset", "employee", False, True, "salesman_cash"),
    ("1200", "Accounts receivable", "asset", "customer", False, True, "accounts_receivable"),
    ("1210", "Employee receivable - shortages", "asset", "employee", False, True, "employee_shortages"),
    ("1220", "Employee salary advances", "asset", "employee", False, True, "employee_advances"),
    ("1300", "Raw material inventory", "asset", "", False, True, "raw_material_inventory"),
    ("1310", "Finished goods inventory", "asset", "", False, True, "finished_goods_inventory"),
    ("1320", "Work in process", "asset", "", False, True, "work_in_process"),
    ("1500", "Property, plant and equipment", "asset", "", False, False, None),
    ("2100", "Accounts payable", "liability", "supplier", False, True, "accounts_payable"),
    ("2110", "Expenses payable", "liability", "", False, True, "expenses_payable"),
    ("2120", "Payroll payable", "liability", "employee", False, True, "payroll_payable"),
    ("2200", "Loans payable", "liability", "", False, False, None),
    ("3100", "Owner's capital", "equity", "", False, False, None),
    ("3200", "Opening balance equity", "equity", "", False, False, "opening_balance_equity"),
    ("3300", "Owner's drawings", "equity", "", False, False, None),
    ("4100", "Sales revenue", "revenue", "", False, True, "sales_revenue"),
    ("4110", "Sales returns", "revenue", "", False, True, "sales_returns"),
    ("4200", "Inventory gains", "revenue", "", False, True, "inventory_gains"),
    ("4900", "Other income", "revenue", "", False, False, None),
    ("5100", "Cost of goods sold", "cost_of_sales", "", False, True, "cost_of_goods_sold"),
    ("5200", "Production losses", "cost_of_sales", "", False, True, "production_losses"),
    ("5300", "Inventory losses", "cost_of_sales", "", False, True, "inventory_losses"),
    ("6100", "Salaries and wages", "expense", "", False, True, "salaries"),
    ("6110", "Sales commission", "expense", "", False, True, "commission"),
    ("6200", "Shortage write-offs", "expense", "", False, True, "shortage_write_offs"),
    ("6210", "Cash over and short", "expense", "", False, True, "cash_over_short"),
    ("6300", "Fuel and vehicle expenses", "expense", "", False, False, None),
    ("6400", "Electricity and utilities", "expense", "", False, False, None),
    ("6500", "Repairs and maintenance", "expense", "", False, False, None),
    ("6600", "Rent", "expense", "", False, False, None),
    ("6900", "Other expenses", "expense", "", False, False, None),
]


def seed(apps, schema_editor):
    Account = apps.get_model("accounting", "Account")
    PostingAccount = apps.get_model("accounting", "PostingAccount")
    for code, name, account_type, party_type, is_cash, system_controlled, key in CHART:
        account, _ = Account.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "account_type": account_type,
                "party_type": party_type,
                "is_cash": is_cash,
                "system_controlled": system_controlled,
            },
        )
        if key:
            PostingAccount.objects.get_or_create(key=key, defaults={"account": account})


class Migration(migrations.Migration):
    dependencies = [("accounting", "0002_append_only")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
