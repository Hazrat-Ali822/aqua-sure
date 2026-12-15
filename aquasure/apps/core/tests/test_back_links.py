"""Pages opened from a top-bar link (Categories, Units, ...) must offer a way back."""

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

# (page that has the back link, page it goes back to, permission needed to see the back link)
BACK_LINKS = (
    ("catalog:category_list", "catalog:product_list", "catalog.view_product"),
    ("catalog:unit_list", "catalog:product_list", "catalog.view_product"),
    ("catalog:conversion_list", "catalog:product_list", "catalog.view_product"),
    ("catalog:container_type_list", "catalog:product_list", "catalog.view_product"),
    ("materials:category_list", "materials:material_list", "materials.view_rawmaterial"),
    ("expenses:category_list", "expenses:expense_list", "expenses.view_expense"),
    ("payroll:component_list", "payroll:structure_list", "payroll.view_salarystructureline"),
    ("commission:plan_list", "commission:calculation_list", "commission.view_commissioncalculation"),
    ("commission:assignment_list", "commission:plan_list", "commission.view_commissionplan"),
    ("containers:transaction_list", "containers:holding_list", "containers.view_customercontainerbalance"),
    ("inventory:movement_list", "inventory:material_stock_list", "inventory.view_stockbalance"),
    ("accounting:posting_rules", "accounting:account_list", "accounting.view_account"),
    ("payments:supplier_balances", "payments:supplier_payment_list", "payments.view_supplierpayment"),
)


class BackLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", "owner@example.com", "pass-12345-Aqua")

    def test_every_back_link_permission_exists(self):
        # A superuser passes any permission check, so a misspelt name would go unnoticed without this.
        for _page, _target, permission in BACK_LINKS:
            app_label, codename = permission.split(".")
            self.assertTrue(
                Permission.objects.filter(content_type__app_label=app_label, codename=codename).exists(),
                permission,
            )

    def test_each_page_links_back_to_where_it_came_from(self):
        self.client.force_login(self.owner)
        for page, target, _permission in BACK_LINKS:
            with self.subTest(page=page):
                response = self.client.get(reverse(page))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'class="account-link topbar-back" href="{reverse(target)}"')

    def test_no_back_link_without_permission_for_the_page_it_points_to(self):
        user = User.objects.create_user("clerk", "clerk@example.com", "pass-12345-Aqua")
        user.user_permissions.add(Permission.objects.get(codename="view_unit"))
        self.client.force_login(user)
        response = self.client.get(reverse("catalog:unit_list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "topbar-back")


class OldBreadcrumbTests(TestCase):
    """The small link above a page title is gone; the top bar carries the way back instead."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", "owner@example.com", "pass-12345-Aqua")

    def test_report_page_goes_back_to_reports_from_the_top_bar(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("reports:receivables"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'class="account-link topbar-back" href="{reverse("reports:index")}"')
        self.assertNotContains(response, "breadcrumb")

    def test_add_form_goes_back_to_its_list_from_the_top_bar(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("catalog:unit_create"))
        self.assertContains(
            response, f'class="account-link topbar-back" href="{reverse("catalog:unit_list")}"'
        )
        self.assertNotContains(response, "breadcrumb")
