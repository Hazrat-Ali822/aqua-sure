import re
from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User
from apps.core.menu import SECTIONS, build_menu, can_open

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
    "inventory:bottle_stock_list",
    "inventory:material_stock_list",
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
        labels = set()
        for section in build_menu(User.objects.get(username="person"))["sections"]:
            labels.add(section["label"])
        for section in SECTIONS:
            labels.update(page.label for page in section.pages)
        for text in (
            "Stock received",
            "Bottles made",
            "Bottle inventory",
            "Material stock",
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
        """Each page the sidebar once linked to is a section link or a tab of the section that holds it."""
        self.login_with_role(roles.OWNER_ADMIN)
        menu = build_menu(User.objects.get(username="person"))
        listed = set(menu["pages"].split())
        for name in OLD_SIDEBAR_URL_NAMES:
            self.assertIn(reverse(name), listed, msg=name)
        # The sidebar itself links to every section.
        home = self.client.get(reverse("dashboard:home"))
        for section in menu["sections"]:
            self.assertContains(home, f'<a href="{section["url"]}"', msg_prefix=section["label"])

    def test_salesman_menu_has_no_accountant_group(self):
        self.login_with_role(roles.SALESMAN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(response, "For accountant")

    def test_menu_label_matches_page_title(self):
        """Each menu page opens with its own name as the heading and is the one open tab of its section."""
        self.login_with_role(roles.OWNER_ADMIN)
        user = User.objects.get(username="person")
        pages = []
        for section in SECTIONS:
            allowed = [page for page in section.pages if can_open(user, page.permission)]
            pages += [
                (page.label, reverse(page.url_name), section.label if len(allowed) > 1 else "")
                for page in allowed
                if page.url_name != "admin:index"
            ]
        self.assertGreater(len(pages), 30)
        for label, url, section_label in pages:
            with self.subTest(label=label):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200, msg=url)
                content = response.content.decode()
                heading = re.search(r"<h1[^>]*>(.*?)</h1>", content, flags=re.DOTALL)
                self.assertIsNotNone(heading, msg=url)
                self.assertIn(label, re.sub(r"<[^>]+>", "", heading.group(1)), msg=f"{label} ({url})")
                top_bar = content.split('<header class="app-topbar">', 1)[1].split("</header>", 1)[0]
                # A section with one page for this user has no tabs.
                if section_label:
                    self.assertIn(f'aria-label="{section_label} pages"', top_bar, msg=url)
                    self.assertEqual(top_bar.count('aria-current="page"'), 1, msg=url)
                    self.assertIn(f'<a href="{url}" aria-current="page">{label}</a>', top_bar, msg=url)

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
