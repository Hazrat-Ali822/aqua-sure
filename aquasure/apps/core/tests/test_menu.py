"""What the menu shows each user: its sections, the page it is on, and the pages to save for offline use."""

from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.core.menu import SECTIONS, build_menu


def section(menu, label):
    return next(item for item in menu["sections"] if item["label"] == label)


class MenuTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", password="a-long-test-password-1")
        cls.nobody = User.objects.create_user("nobody", password="a-long-test-password-1")

    def clerk(self, *codenames):
        user = User.objects.create_user("clerk", password="a-long-test-password-1")
        user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
        return user

    def test_every_page_has_a_unique_label_and_key_in_its_section(self):
        for item in SECTIONS:
            with self.subTest(section=item.label):
                self.assertEqual(len({page.label for page in item.pages}), len(item.pages))
                keys = [page.key for page in item.pages if page.key]
                self.assertEqual(len(set(keys)), len(keys))

    def test_stock_is_raw_material_and_inventory_is_the_made_bottles(self):
        menu = build_menu(self.owner, nav_key="material_stock")
        self.assertEqual(section(menu, "Stock")["current"], "true")
        self.assertEqual(menu["tabs_label"], "Stock")
        self.assertEqual([tab["label"] for tab in menu["tabs"]], ["Material in godown", "Stock history"])
        menu = build_menu(self.owner, nav_key="bottle_stock")
        self.assertEqual(section(menu, "Inventory")["current"], "page")
        self.assertEqual(section(menu, "Stock")["current"], "")

    def test_bottles_with_customers_and_bottles_in_and_out_share_one_tab(self):
        menu = build_menu(self.owner, nav_key="container_history")
        self.assertEqual(
            [tab["label"] for tab in menu["tabs"]], ["Pending bottles", "Bottles with customers"]
        )
        self.assertEqual(
            [page["label"] for page in menu["subtabs"]], ["Bottles with customers", "Bottles in and out"]
        )

    def test_salary_advances_and_commission_share_one_staff_pay_tab(self):
        menu = build_menu(self.owner, nav_key="advances")
        self.assertEqual([tab["label"] for tab in menu["tabs"]], ["Expenses", "Staff pay"])
        self.assertEqual([tab["label"] for tab in menu["tabs"] if tab["current"]], ["Staff pay"])
        self.assertEqual(
            [page["label"] for page in menu["subtabs"]],
            ["Salaries", "Salary setup", "Advances", "Commission"],
        )

    def test_a_section_links_to_its_first_page_the_user_may_open(self):
        # A salesman who may see deliveries but not loads lands on deliveries.
        user = self.clerk("view_delivery", "view_employeeshortage")
        menu = build_menu(user)
        self.assertEqual(section(menu, "Delivery")["url"], reverse("route_sales:drop_list"))

    def test_a_section_with_nothing_the_user_may_open_is_not_shown(self):
        menu = build_menu(self.nobody)
        self.assertEqual([item["label"] for item in menu["sections"]], ["Home", "Waiting to send"])
        self.assertNotIn(reverse("sales:invoice_list"), menu["pages"].split())

    def test_a_section_with_one_page_for_this_user_is_that_page_and_has_no_tabs(self):
        user = self.clerk("view_salesinvoice")
        menu = build_menu(user, nav_key="invoices")
        selling = section(menu, "Selling")
        self.assertEqual(selling["url"], reverse("sales:invoice_list"))
        self.assertEqual(selling["current"], "page")
        self.assertEqual(menu["tabs"], [])

    def test_the_open_section_is_marked_and_its_pages_are_the_tabs(self):
        menu = build_menu(self.owner, nav_key="payments")
        self.assertEqual(section(menu, "Selling")["current"], "true")
        self.assertEqual(menu["tabs_label"], "Selling")
        self.assertEqual(
            [tab["label"] for tab in menu["tabs"]], ["Sell", "Bills and orders", "Customer accounts"]
        )
        self.assertEqual([tab["label"] for tab in menu["tabs"] if tab["current"]], ["Customer accounts"])
        self.assertEqual([page["label"] for page in menu["subtabs"]], ["Customer balances", "Money received"])
        self.assertEqual([page["label"] for page in menu["subtabs"] if page["current"]], ["Money received"])
        self.assertEqual([item["label"] for item in menu["sections"] if item["current"]], ["Selling"])

    def test_keys_match_whole_keys_only(self):
        menu = build_menu(self.owner, nav_key="chart_of_accounts")
        self.assertEqual([tab["label"] for tab in menu["tabs"] if tab["current"]], ["Chart of accounts"])
        self.assertEqual(menu["tabs_label"], "For accountant")
        menu = build_menu(self.owner, nav_key="accounts")
        current = [page["label"] for page in menu["subtabs"] if page["current"]]
        self.assertEqual(current, ["Customer balances"])

    def test_pages_without_a_nav_key_are_found_by_their_url_namespace(self):
        menu = build_menu(self.owner, namespace="audit")
        self.assertEqual([tab["label"] for tab in menu["tabs"] if tab["current"]], ["Activity log"])
        menu = build_menu(self.owner, namespace="website_staff")
        self.assertEqual(section(menu, "Website messages")["current"], "page")
        self.assertEqual(menu["tabs"], [])
        menu = build_menu(self.owner, namespace="dashboard")
        self.assertEqual(section(menu, "Home")["current"], "page")
        self.assertEqual(menu["tabs"], [])

    def test_the_nav_key_wins_over_the_namespace(self):
        menu = build_menu(self.owner, nav_key="invoices", namespace="dashboard")
        self.assertEqual(section(menu, "Selling")["current"], "true")
        self.assertEqual(section(menu, "Home")["current"], "")

    def test_a_page_the_menu_does_not_know_opens_no_section(self):
        menu = build_menu(self.owner, nav_key="", namespace="catalog")
        self.assertEqual([item["label"] for item in menu["sections"] if item["current"]], [])
        self.assertEqual(menu["tabs"], [])

    def test_waiting_to_send_carries_its_count_badge(self):
        menu = build_menu(self.nobody)
        self.assertEqual(section(menu, "Waiting to send")["badge"], "waiting")
        self.assertEqual(section(menu, "Home")["badge"], "")

    def test_the_pages_to_save_offline_are_exactly_the_pages_the_user_may_open(self):
        user = self.clerk("view_salesinvoice", "view_customer")
        pages = build_menu(user)["pages"].split()
        self.assertIn(reverse("sales:invoice_list"), pages)
        self.assertIn(reverse("customers:customer_list"), pages)
        self.assertNotIn(reverse("sales:order_list"), pages)
        self.assertNotIn(reverse("accounting:trial_balance"), pages)

    def test_the_menu_never_sends_anyone_to_the_django_admin(self):
        """The admin site is for whoever sets the system up; it has its own look and its own address."""
        admin_address = "/" + settings.ADMIN_URL.lstrip("/")
        self.assertNotIn(admin_address, build_menu(self.owner)["pages"])
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(reverse("dashboard:home")), f'href="{admin_address}')
