"""Server-side permission checks for every master-data screen."""

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.core.tests.helpers import make_user, sync_roles

SCREENS = {
    "catalog:product": "catalog.product",
    "catalog:price": "catalog.productprice",
    "catalog:category": "catalog.productcategory",
    "catalog:unit": "catalog.unit",
    "catalog:conversion": "catalog.unitconversion",
    "materials:material": "materials.rawmaterial",
    "materials:category": "materials.rawmaterialcategory",
    "suppliers:supplier": "suppliers.supplier",
    "customers:customer": "customers.customer",
    "employees:employee": "employees.employee",
    "delivery:vehicle": "delivery.vehicle",
    "inventory:warehouse": "inventory.warehouse",
}


class MasterDataAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()

    def test_anonymous_users_are_sent_to_login(self):
        for prefix in SCREENS:
            for suffix in ("list", "create"):
                url = reverse(f"{prefix}_{suffix}")
                with self.subTest(url=url):
                    self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_user_without_role_is_forbidden_everywhere(self):
        self.client.force_login(make_user("nobody"))
        for prefix in SCREENS:
            for suffix in ("list", "create"):
                with self.subTest(screen=f"{prefix}_{suffix}"):
                    self.assertEqual(self.client.get(reverse(f"{prefix}_{suffix}")).status_code, 403)

    def test_auditor_can_view_but_not_add(self):
        self.client.force_login(make_user("auditor", roles.AUDITOR))
        for prefix in SCREENS:
            with self.subTest(screen=prefix):
                self.assertEqual(self.client.get(reverse(f"{prefix}_list")).status_code, 200)
                self.assertEqual(self.client.get(reverse(f"{prefix}_create")).status_code, 403)
                self.assertEqual(self.client.post(reverse(f"{prefix}_create"), {}).status_code, 403)

    def test_owner_can_open_every_add_screen(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        for prefix in SCREENS:
            with self.subTest(screen=prefix):
                self.assertEqual(self.client.get(reverse(f"{prefix}_create")).status_code, 200)

    def test_role_boundaries_follow_the_srs(self):
        cases = (
            (roles.SALES_OFFICER, "customers:customer_create", 200),
            (roles.SALES_OFFICER, "catalog:price_create", 403),
            (roles.SALES_OFFICER, "suppliers:supplier_list", 403),
            (roles.PURCHASING_OFFICER, "suppliers:supplier_create", 200),
            (roles.PURCHASING_OFFICER, "materials:material_create", 200),
            (roles.PURCHASING_OFFICER, "customers:customer_list", 403),
            (roles.HR_PAYROLL, "employees:employee_create", 200),
            (roles.HR_PAYROLL, "customers:customer_list", 403),
            (roles.SALESMAN, "catalog:price_list", 200),
            (roles.SALESMAN, "catalog:price_create", 403),
            (roles.DRIVER, "delivery:vehicle_list", 200),
            (roles.DRIVER, "employees:employee_list", 403),
        )
        for index, (role, url_name, expected) in enumerate(cases):
            with self.subTest(role=role, url=url_name):
                self.client.force_login(make_user(f"user{index}", role))
                self.assertEqual(self.client.get(reverse(url_name)).status_code, expected)

    def test_sprint_three_screens_are_permission_checked(self):
        lists = (
            "purchases:purchase_list",
            "purchases:receipt_list",
            "purchases:purchase_history",
            "production:batch_list",
            "production:recipe_list",
            "production:parameter_list",
            "inventory:bottle_stock_list",
            "inventory:material_stock_list",
            "inventory:movement_list",
        )
        creates = (
            "purchases:purchase_create",
            "production:batch_create",
            "production:recipe_create",
            "production:parameter_create",
            "inventory:adjustment_create",
            "inventory:bottle_removal_create",
            "inventory:bottle_add_create",
        )
        self.client.force_login(make_user("nobody"))
        for name in lists + creates:
            with self.subTest(user="nobody", url=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.client.force_login(make_user("auditor", roles.AUDITOR))
        for name in lists:
            with self.subTest(user="auditor", url=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for name in creates:
            with self.subTest(user="auditor", url=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_sidebar_shows_only_permitted_master_data(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, reverse("customers:customer_list"))
        self.assertContains(response, reverse("catalog:price_list"))
        self.assertNotContains(response, reverse("suppliers:supplier_list"))
        self.assertNotContains(response, reverse("employees:employee_list"))
