import uuid
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import access, roles
from apps.accounts.models import User
from apps.core.tests import factories
from apps.inventory.models import MovementType
from apps.inventory.services import StockLine as PostedStockLine
from apps.inventory.services import post_movement
from apps.production.models import Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, complete_batch, plan_batch

D = Decimal


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sync_roles", stdout=StringIO())

    def login_with_role(self, role=None):
        user = User.objects.create_user("person", password="x-long-password-1")
        if role:
            user.groups.add(Group.objects.get(name=role))
        self.client.force_login(user)
        return user

    def test_anonymous_user_is_sent_to_login(self):
        url = reverse("dashboard:home")
        self.assertRedirects(self.client.get(url), reverse("accounts:login") + "?next=" + url)

    def test_dashboard_has_no_website_or_security_tiles(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(response, "website enquiries")
        self.assertNotContains(response, "Failed sign-ins")
        self.assertNotContains(response, "Your access")

    def test_owner_sees_all_sections(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        # Sidebar entries share these words, so each is matched by the home page's own card markup.
        for markup in (
            f'<h3><a href="{reverse("purchases:receipt_list")}">Material that arrived</a></h3>',
            f'<h3><a href="{reverse("reports:production")}">Bottles made</a></h3>',
            f'<h3><a href="{reverse("reports:sales")}">Sales</a></h3>',
            f'<h3><a href="{reverse("payments:payment_list")}">Money received</a></h3>',
            '<h2 id="collect-title">Money to collect</h2>',
            '<h2 id="stock-title">Stock in godown</h2>',
            'id="period-1-title">Today</h2>',
            'id="period-2-title">This month</h2>',
        ):
            self.assertContains(response, markup)
        for url_name, label in (
            ("purchases:purchase_list", "Receive stock"),
            ("production:batch_create", "Plan bottles to make"),
            ("sales:invoice_create", "New sale"),
            ("payments:payment_create", "Money received"),
            ("expenses:expense_create", "New expense"),
            ("route_sales:load_list", "Salesman loads"),
        ):
            self.assertContains(response, f'<a class="quick-action" href="{reverse(url_name)}">')
            self.assertContains(response, f"</span>{label}</a>")
        self.assertEqual(len(response.context["quick_actions"]), 6)
        self.assertEqual([period["label"] for period in response.context["periods"]], ["Today", "This month"])

    def test_chosen_dates_replace_today_and_this_month(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"), {"start": "2026-01-01", "end": "2026-01-31"})
        self.assertEqual([p["label"] for p in response.context["periods"]], ["1 Jan 2026 to 31 Jan 2026"])
        self.assertContains(response, "30 days")

    def test_empty_install_renders(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nothing yet")

    def test_user_without_role_sees_plain_message(self):
        self.login_with_role()
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, "Your account has no work areas yet. Ask the owner to give you access.")
        self.assertFalse(response.context["has_anything"])
        self.assertEqual(response.context["periods"], [])
        self.assertIsNone(response.context["money_to_collect"])
        self.assertIsNone(response.context["stock"])
        self.assertNotContains(response, "<h2")

    def test_a_person_with_only_extra_access_is_not_told_they_have_no_work_areas(self):
        user = self.login_with_role()
        access.save_levels(user, {"customers": "view"})
        response = self.client.get(reverse("dashboard:home"))
        self.assertTrue(response.context["has_anything"])
        self.assertNotContains(response, "Your account has no work areas yet")

    def test_figures_are_limited_to_the_users_permissions(self):
        self.login_with_role(roles.PRODUCTION_SUPERVISOR)
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, "Bottles made")
        self.assertNotContains(response, "Money to collect")
        self.assertNotContains(response, reverse("reports:sales"))
        self.assertIsNone(response.context["money_to_collect"])
        for period in response.context["periods"]:
            self.assertIsNone(period["sales"])
            self.assertIsNone(period["money_received"])

    def test_storekeeper_sees_no_money(self):
        self.login_with_role(roles.STOREKEEPER)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        # The sidebar menu may contain the word "Sales", so the Sales card is checked by its own markup.
        for text in ("PKR", "Money to collect", f'<h3><a href="{reverse("reports:sales")}">Sales</a></h3>'):
            self.assertNotContains(response, text)

    def test_money_to_collect_is_shown_once_for_owner(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.content.decode().count("Money to collect"), 1)

    def test_each_figure_follows_its_permission(self):
        card = '<h3><a href="{}">'
        markers = {
            "stock_received": card.format(reverse("purchases:receipt_list")),
            "bottles_made": card.format(reverse("reports:production")),
            "sales": card.format(reverse("reports:sales")),
            "money_received": card.format(reverse("payments:payment_list")),
            "money_to_collect": 'class="dash-label"',
            "stock": 'id="stock-title"',
        }
        cases = (
            ("stock_received", ["purchases.view_purchasereceipt"]),
            ("bottles_made", ["reports.view_production_report"]),
            ("sales", ["reports.view_sales_report"]),
            ("money_received", ["payments.view_customerpayment", "reports.view_sales_report"]),
            ("money_to_collect", ["reports.view_receivables_report"]),
            ("stock", ["inventory.view_stockbalance"]),
        )
        for index, (figure, perms) in enumerate(cases):
            with self.subTest(figure=figure):
                user = User.objects.create_user(f"only-{index}", password="x-long-password-1")
                for perm in perms:
                    app_label, codename = perm.split(".")
                    user.user_permissions.add(
                        Permission.objects.get(content_type__app_label=app_label, codename=codename)
                    )
                self.client.force_login(user)
                html = self.client.get(reverse("dashboard:home")).content.decode()
                for other, marker in markers.items():
                    # Sales permission alone also yields the Sales card, but never Money received.
                    expected = other == figure or (figure == "money_received" and other == "sales")
                    self.assertEqual(marker in html, expected, f"{other} for user holding {perms}")

    def test_payment_permission_without_sales_report_hides_money_received(self):
        user = User.objects.create_user("payer", password="x-long-password-1")
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label="payments", codename="view_customerpayment")
        )
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.context["periods"], [])
        self.assertNotContains(response, reverse("payments:payment_list") + '">Money received')

    def test_receivables_permission_alone_shows_only_money_to_collect(self):
        user = User.objects.create_user("collector", password="x-long-password-1")
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label="reports", codename="view_receivables_report")
        )
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard:home"))
        self.assertIsNotNone(response.context["money_to_collect"])
        self.assertEqual(response.context["periods"], [])
        self.assertIsNone(response.context["stock"])
        self.assertEqual(response.context["quick_actions"], [])
        self.assertContains(response, "Money to collect", count=1)


class DashboardFiguresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sync_roles", stdout=StringIO())
        cls.user = factories.user("maker")
        cls.main = factories.warehouse()
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.bottle = factories.returnable_variant()
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[PostedStockLine(cls.cap, qty_in=D("1000"), unit_cost=D("10"))],
            user=cls.user,
            reason="opening",
        )
        recipe = Recipe(
            product_variant=cls.bottle,
            recipe_code="std-19l",
            output_qty=D("100"),
            effective_from=timezone.localdate().replace(year=2020),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=cls.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=cls.user)

    def make_batch(self, planned, made, cap_used, variant=None):
        batch = plan_batch(
            product_variant=variant or self.bottle,
            warehouse=self.main,
            production_date=timezone.localdate(),
            planned_qty=D(planned),
            user=self.user,
        )
        complete_batch(
            batch,
            actual_qty=D(made),
            accepted_qty=D(made),
            rejected_qty=D("0"),
            consumption={self.cap.pk: D(cap_used)},
            checks=[],
            user=self.user,
            completion_key=uuid.uuid4(),
        )

    def open_dashboard(self):
        owner = User.objects.create_user("boss", password="x-long-password-1")
        owner.groups.add(Group.objects.get(name=roles.OWNER_ADMIN))
        self.client.force_login(owner)
        return self.client.get(reverse("dashboard:home"))

    def test_shortfall_warning_text(self):
        self.make_batch(100, 95, 100)
        response = self.open_dashboard()
        self.assertContains(response, "5 fewer than planned")

    def test_material_figures_drop_trailing_zeros(self):
        # 484 bottles at 100 caps per 1000 bottles plan 48.4 caps.
        litre = factories.variant("AS-1L", D("1"))
        recipe = Recipe(
            product_variant=litre,
            recipe_code="std-1l",
            output_qty=D("1000"),
            effective_from=timezone.localdate().replace(year=2020),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=self.user)
        self.make_batch("484", "484", "48", variant=litre)
        response = self.open_dashboard()
        self.assertContains(response, "used of 48.4 planned")
        self.assertNotContains(response, "48.400")

    def test_overuse_warning_text(self):
        self.make_batch(100, 100, 120)
        response = self.open_dashboard()
        self.assertContains(response, "used more than planned")
