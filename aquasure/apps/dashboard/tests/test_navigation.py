import re
from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User

# Every page the sidebar linked to before it was regrouped (admin:index is staff-only and excluded).
OLD_SIDEBAR_URL_NAMES = (
    "dashboard:home",
    "website_staff:enquiry_list",
    "reports:index",
    "audit:event_list",
    "sales:order_list",
    "sales:invoice_list",
    "sales:return_list",
    "payments:payment_list",
    "payments:account_list",
    "containers:holding_list",
    "route_sales:load_list",
    "route_sales:drop_list",
    "route_sales:shortage_list",
    "expenses:expense_list",
    "accounting:journal_list",
    "accounting:account_list",
    "accounting:period_list",
    "accounting:trial_balance",
    "accounting:profit_loss",
    "accounting:balance_sheet",
    "accounting:reconciliation",
    "payroll:period_list",
    "payroll:structure_list",
    "payroll:advance_list",
    "commission:calculation_list",
    "purchases:purchase_list",
    "purchases:receipt_list",
    "payments:supplier_payment_list",
    "production:batch_list",
    "production:recipe_list",
    "production:parameter_list",
    "inventory:balance_list",
    "inventory:movement_list",
    "catalog:product_list",
    "catalog:price_list",
    "materials:material_list",
    "customers:customer_list",
    "suppliers:supplier_list",
    "employees:employee_list",
    "delivery:vehicle_list",
    "inventory:warehouse_list",
)


class SidebarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sync_roles", stdout=StringIO())

    def login_with_role(self, role):
        user = User.objects.create_user("person", password="x-long-password-1")
        user.groups.add(Group.objects.get(name=role))
        self.client.force_login(user)

    def test_owner_menu_uses_plain_names(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        nav = response.content.decode().split('<ul class="app-nav">', 1)[1].split("</nav>", 1)[0]
        labels = {
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", inner)).strip()
            for inner in re.findall(
                r"<(?:a|summary)(?=[\s>])[^>]*>(.*?)</(?:a|summary)>", nav, flags=re.DOTALL
            )
        }
        for text in (
            "Stock received",
            "Bottles made",
            "Stock in godown",
            "Money received",
            "Customer balances",
            "Bottles with customers",
            "Salesman loads",
            "Godowns",
            "For accountant",
            "Activity log",
            "Website messages",
            "Month closing",
            "Ledger check",
        ):
            self.assertIn(text, labels)
        for text in ("Goods receipts", "Master data", "Stock on hand", "Audit log", "Website enquiries"):
            self.assertNotIn(text, labels)

    def test_every_old_link_still_present_for_owner(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        for name in OLD_SIDEBAR_URL_NAMES:
            self.assertContains(response, f'href="{reverse(name)}"', msg_prefix=name)

    def test_salesman_menu_has_no_accountant_group(self):
        self.login_with_role(roles.SALESMAN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(response, "For accountant")

    def test_menu_label_matches_page_title(self):
        self.login_with_role(roles.OWNER_ADMIN)
        home = self.client.get(reverse("dashboard:home")).content.decode()
        nav = home.split('<ul class="app-nav">', 1)[1].split("</nav>", 1)[0]
        links = re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', nav, flags=re.DOTALL)
        self.assertGreater(len(links), 30)
        for url, inner in links:
            label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", inner)).strip()
            if label == "Users and settings":
                continue
            response = self.client.get(url, follow=True)
            self.assertEqual(response.status_code, 200, msg=url)
            heading = re.search(r"<h1[^>]*>(.*?)</h1>", response.content.decode(), flags=re.DOTALL)
            self.assertIsNotNone(heading, msg=url)
            self.assertIn(label, re.sub(r"<[^>]+>", "", heading.group(1)), msg=f"{label} ({url})")

    def test_add_buttons_use_plain_names(self):
        self.login_with_role(roles.OWNER_ADMIN)
        for url_name, text in (
            ("purchases:purchase_list", "New order to supplier"),
            ("production:parameter_list", "New quality check"),
            ("inventory:warehouse_list", "New godown"),
            ("sales:order_list", "New customer order"),
            ("sales:invoice_list", "New sale"),
            ("production:batch_list", "Plan bottles to make"),
            ("payments:payment_list", "New money received"),
        ):
            self.assertContains(self.client.get(reverse(url_name)), text, msg_prefix=url_name)
