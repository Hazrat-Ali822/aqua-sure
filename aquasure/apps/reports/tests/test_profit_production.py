"""The owner's "Profit and production" page, its sidebar link and the dashboard card."""

import re
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import Account
from apps.accounting.reports import profit_and_loss
from apps.accounting.services import account_for, credit, debit, post_manual_journal
from apps.accounts.models import User
from apps.accounts.roles import OWNER_ADMIN, PRODUCTION_SUPERVISOR
from apps.core.crud import money
from apps.core.tests import factories
from apps.core.tests.helpers import PASSWORD, make_user, sync_roles
from apps.expenses.models import Expense, ExpenseCategory, PaymentMode
from apps.expenses.services import approve_expense, assign_expense_number
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput
from apps.production.models import ProductionBatch, Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, complete_batch, plan_batch
from apps.reports.profit import month_choices, month_range, month_summary, product_sales
from apps.sales.services import InvoiceLine, post_counter_sale

D = Decimal
TODAY = timezone.localdate()
MONTH_START = TODAY.replace(day=1)
MONTH_END = (MONTH_START + timedelta(days=32)).replace(day=1) - timedelta(days=1)
LAST_MONTH_END = MONTH_START - timedelta(days=1)
LAST_MONTH_START = LAST_MONTH_END.replace(day=1)
URL = reverse("reports:profit_production")
OTHER_LINE = "Other sales income and costs (not by product)"


class ProfitProductionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.main = factories.warehouse(is_default=True)
        cls.bottle = factories.variant("AS-19L")
        factories.price(cls.bottle, "100.00")
        cls.material = factories.material("PRE", "Preform")
        post_adjustment(
            warehouse=cls.main,
            lines=[
                StockLine(cls.bottle, qty_in=D("100"), unit_cost=D("40")),
                StockLine(cls.material, qty_in=D("1000"), unit_cost=D("1")),
            ],
            user=cls.owner,
            movement_date=MONTH_START,
            reason=AdjustmentReason.OPENING,
        )
        # Sales 1,000; cost of the bottles sold 400.
        post_counter_sale(
            customer=factories.customer("SHOP", "Corner Shop", credit_limit=D("100000")),
            warehouse=cls.main,
            lines=[InvoiceLine(cls.bottle, D("10"))],
            invoice_date=TODAY,
            user=cls.owner,
            payment=PaymentInput(D("1000"), PaymentMethod.CASH),
            submission_key=uuid.uuid4(),
        )
        # Electricity 1,500, approved and paid from cash: the month ends in a loss.
        category = ExpenseCategory.objects.create(
            code="ELEC", name="Electricity", expense_account=Account.objects.get(code="6400")
        )
        expense = Expense(
            category=category,
            expense_date=TODAY,
            description="Electricity bill",
            amount=D("1500"),
            payment_mode=PaymentMode.PAID,
            paid_from=account_for("cash_in_hand"),
            created_by=cls.owner,
        )
        with transaction.atomic():
            assign_expense_number(expense)
            expense.save()
        approve_expense(expense, user=cls.owner)
        # A batch that made fewer bottles than planned, because of a power cut.
        made = factories.variant("AS-1.5L", D("1.5"))
        recipe = Recipe(
            product_variant=made,
            recipe_code="std",
            output_qty=D("1"),
            effective_from=TODAY.replace(year=2020),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=cls.material, quantity_required=D("1"))
        approve_recipe(recipe, user=cls.owner)
        batch = plan_batch(
            product_variant=made,
            warehouse=cls.main,
            production_date=TODAY,
            planned_qty=D("100"),
            user=cls.owner,
        )
        complete_batch(
            batch,
            actual_qty=D("80"),
            accepted_qty=D("78"),
            rejected_qty=D("2"),
            consumption={cls.material.pk: D("80")},
            checks=[],
            user=cls.owner,
            completion_key=uuid.uuid4(),
            shortfall_reason=ProductionBatch.ShortfallReason.POWER_CUT,
            shortfall_note="Two hours",
        )

    def get(self, user=None, **params):
        self.client.force_login(user or self.owner)
        return self.client.get(URL, params)

    def other_income(self, amount="5000"):
        post_manual_journal(
            entry_date=TODAY,
            description="Scrap sold",
            lines=[
                debit(account_for("cash_in_hand"), D(amount)),
                credit(Account.objects.get(code="4900"), D(amount)),
            ],
            user=self.owner,
        )

    def user_with(self, *codenames):
        user = User.objects.create_user("limited", password=PASSWORD)
        for name in codenames:
            app_label, codename = name.split(".")
            user.user_permissions.add(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )
        return User.objects.get(pk=user.pk)

    # ---- Section 1 ------------------------------------------------------------------------------

    def test_profit_equals_the_accountants_report_for_the_same_month(self):
        statement = profit_and_loss(MONTH_START, MONTH_END)
        summary = month_summary(MONTH_START, MONTH_END)
        self.assertEqual(summary.profit, statement.net_profit)
        self.assertEqual(summary.sales, statement.revenue.total)
        self.assertEqual(summary.cost_of_sales, statement.cost_of_sales.total)
        self.assertEqual(summary.other_costs, statement.expenses.total)

        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["summary"].profit, statement.net_profit)
        self.client.force_login(self.owner)
        accountant = self.client.get(
            reverse("accounting:profit_loss"),
            {"start": MONTH_START.isoformat(), "end": MONTH_END.isoformat()},
        )
        figure = money(abs(statement.net_profit))
        self.assertContains(accountant, figure)
        self.assertContains(response, figure)

    def test_loss_is_written_as_the_word_loss(self):
        summary = month_summary(MONTH_START, MONTH_END)
        self.assertLess(summary.profit, 0)
        response = self.get()
        self.assertContains(response, '<th scope="row">Loss</th>')
        self.assertNotContains(response, '<th scope="row">Profit</th>')
        self.assertContains(response, "Money from sales")
        self.assertContains(response, "Cost of bottles sold")
        self.assertContains(response, "Other costs")
        self.assertContains(response, "Electricity and utilities")

    def test_profit_is_written_as_the_word_profit(self):
        self.other_income()
        response = self.get()
        self.assertGreater(response.context["summary"].profit, 0)
        self.assertContains(response, '<th scope="row">Profit</th>')
        self.assertNotContains(response, '<th scope="row">Loss</th>')

    def test_other_costs_are_listed_largest_first(self):
        post_manual_journal(
            entry_date=TODAY,
            description="Rent",
            lines=[
                debit(Account.objects.get(code="6600"), D("3000")),
                credit(account_for("cash_in_hand"), D("3000")),
            ],
            user=self.owner,
        )
        lines = month_summary(MONTH_START, MONTH_END).other_cost_lines
        self.assertEqual([line.name for line in lines], ["Rent", "Electricity and utilities"])

    # ---- Month picker ----------------------------------------------------------------------------

    def test_month_picker_offers_twelve_months_and_no_future_month(self):
        choices = month_choices(TODAY)
        self.assertEqual(len(choices), 12)
        self.assertEqual(choices[0][0], f"{TODAY:%Y-%m}")
        self.assertEqual(choices[1][0], f"{LAST_MONTH_START:%Y-%m}")
        self.assertTrue(all(value <= f"{TODAY:%Y-%m}" for value, _label in choices))
        self.assertEqual(choices[0][1], f"{TODAY:%B %Y}")
        response = self.get()
        self.assertContains(response, f'<option value="{TODAY:%Y-%m}" selected>')
        self.assertContains(response, '<select name="month" id="id_month">')

    def test_a_past_month_shows_its_first_to_last_day(self):
        self.assertEqual(month_range(f"{LAST_MONTH_START:%Y-%m}", TODAY), (LAST_MONTH_START, LAST_MONTH_END))
        response = self.get(month=f"{LAST_MONTH_START:%Y-%m}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            (response.context["start"], response.context["end"]), (LAST_MONTH_START, LAST_MONTH_END)
        )
        # Nothing happened last month: all zeros, no batches, no products, no other line.
        self.assertEqual(response.context["summary"].profit, D("0"))
        self.assertEqual(response.context["batches"].rows, [])
        self.assertEqual(response.context["products"].lines, [])
        self.assertIsNone(response.context["products"].other)
        self.assertNotContains(response, OTHER_LINE)
        self.assertContains(response, f'<option value="{LAST_MONTH_START:%Y-%m}" selected>')

    def test_bad_or_future_month_falls_back_to_this_month(self):
        future = MONTH_END + timedelta(days=1)
        old = MONTH_START.replace(year=MONTH_START.year - 2)
        for value in ("bad", "2026-13", "", f"{future:%Y-%m}", f"{old:%Y-%m}", "2026-1"):
            with self.subTest(value=value):
                self.assertEqual(month_range(value, TODAY), (MONTH_START, MONTH_END))
                response = self.get(month=value)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["start"], MONTH_START)

    def test_month_boundaries_include_first_and_last_day(self):
        self.assertEqual(month_range("2024-02", date(2024, 12, 31)), (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(month_range("2024-12", date(2024, 12, 31)), (date(2024, 12, 1), date(2024, 12, 31)))
        self.assertEqual(month_range("2024-01", date(2024, 12, 31)), (date(2024, 1, 1), date(2024, 1, 31)))
        self.assertEqual(month_range("2023-12", date(2024, 12, 31)), (date(2024, 12, 1), date(2024, 12, 31)))

    # ---- Section 2 ---------------------------------------------------------------------------------

    def test_batch_rows_show_why_fewer(self):
        response = self.get()
        self.assertContains(response, "Bottles made this month")
        self.assertContains(response, "Power cut: Two hours")
        self.assertContains(response, "Should make")
        self.assertContains(response, "Cost per good bottle")
        batches = response.context["batches"]
        self.assertEqual(len(batches.rows), 1)
        self.assertEqual(batches.total_planned, D("100"))
        self.assertEqual(batches.total_made, D("80"))
        self.assertEqual(batches.total_good, D("78"))
        self.assertEqual(batches.total_bad, D("2"))
        self.assertEqual(batches.total_material_cost, D("80.00"))

    # ---- Section 3 ---------------------------------------------------------------------------------

    def test_products_add_up_to_section_one_with_a_manual_journal_to_revenue(self):
        self.other_income("5000")
        summary = month_summary(MONTH_START, MONTH_END)
        products = product_sales(MONTH_START, MONTH_END, summary)
        self.assertEqual(len(products.lines), 1)
        line = products.lines[0]
        self.assertEqual((line.quantity, line.sales, line.cost), (D("10"), D("1000.00"), D("400.00")))
        self.assertEqual(line.earned, D("600.00"))
        self.assertIsNotNone(products.other)
        self.assertEqual(products.other.sales, D("5000.00"))
        self.assertEqual(products.total_sales, summary.sales)
        self.assertEqual(products.total_cost, summary.cost_of_sales)
        self.assertEqual(products.total_earned, summary.sales - summary.cost_of_sales)
        self.assertContains(self.get(), OTHER_LINE)

    def test_product_sales_works_without_a_summary(self):
        self.assertEqual(
            product_sales(MONTH_START, MONTH_END).total_sales, month_summary(MONTH_START, MONTH_END).sales
        )

    # ---- Permissions -------------------------------------------------------------------------------

    def test_production_report_without_financial_reports_sees_no_money(self):
        supervisor = make_user("supervisor", PRODUCTION_SUPERVISOR)
        self.assertEqual(self.get(supervisor).status_code, 403)
        home = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(home, "Profit this month")
        self.assertNotContains(home, "Loss this month")
        self.assertNotContains(home, f'href="{URL}"')

    def test_financial_reports_without_production_report_sees_no_batch_rows(self):
        user = self.user_with("accounting.view_financial_reports")
        response = self.get(user)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Money from sales")
        self.assertNotContains(response, "Bottles made this month")
        self.assertNotContains(response, "Power cut")
        self.assertIsNone(response.context["batches"])
        # Links go only to screens the user may open.
        self.assertContains(response, reverse("accounting:profit_loss"))
        self.assertNotContains(response, reverse("reports:sales"))

    def test_financial_reports_without_sales_report_sees_no_bottles_sold_section(self):
        user = self.user_with("accounting.view_financial_reports")
        response = self.get(user)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Money from sales")
        self.assertNotContains(response, "Bottles sold")
        self.assertNotContains(response, "Earned on bottles")
        self.assertIsNone(response.context["products"])

    def test_financial_and_sales_reports_see_bottles_sold_but_no_batch_rows(self):
        user = self.user_with("accounting.view_financial_reports", "reports.view_sales_report")
        response = self.get(user)
        self.assertContains(response, "Bottles sold this month")
        self.assertContains(response, "Earned on bottles")
        self.assertNotContains(response, "Bottles made this month")
        self.assertIsNotNone(response.context["products"])

    def test_headings_say_this_month_for_the_current_month(self):
        response = self.get()
        self.assertContains(response, "Money this month")
        self.assertContains(response, "Bottles made this month")
        self.assertContains(response, "Bottles sold this month")

    def test_from_and_to_dates_replace_the_month(self):
        response = self.get(start=TODAY.isoformat(), end=TODAY.isoformat(), month="bad")
        self.assertEqual((response.context["start"], response.context["end"]), (TODAY, TODAY))
        this_month = self.get(start=MONTH_START.isoformat(), end=TODAY.isoformat())
        self.assertContains(this_month, "Money this month")

    def test_headings_name_a_past_month(self):
        label = f"{LAST_MONTH_START:%B %Y}"
        response = self.get(month=f"{LAST_MONTH_START:%Y-%m}")
        self.assertContains(response, f"Money in {label}")
        self.assertContains(response, f"Bottles made in {label}")
        self.assertContains(response, f"Bottles sold in {label}")
        self.assertNotContains(response, "this month")

    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)

    # ---- Dashboard and sidebar ---------------------------------------------------------------------

    def test_dashboard_card_equals_the_page_figure(self):
        self.client.force_login(self.owner)
        home = self.client.get(reverse("dashboard:home"))
        page = self.get()
        self.assertEqual(home.context["profit"].profit, page.context["summary"].profit)
        self.assertContains(home, '<h2 id="profit-title">Loss this month</h2>')
        self.assertContains(home, money(abs(page.context["summary"].profit)))
        self.assertContains(home, f'href="{URL}"')

    def test_dashboard_card_says_profit_when_positive(self):
        self.other_income()
        self.client.force_login(self.owner)
        home = self.client.get(reverse("dashboard:home"))
        self.assertContains(home, '<h2 id="profit-title">Profit this month</h2>')

    def test_sidebar_link_sits_above_reports_and_matches_the_heading(self):
        self.client.force_login(self.owner)
        home = self.client.get(reverse("dashboard:home")).content.decode()
        nav = home.split('<ul class="app-nav">', 1)[1].split("</nav>", 1)[0]
        match = re.search(rf'<a href="{re.escape(URL)}"[^>]*>(.*?)</a>', nav, flags=re.DOTALL)
        self.assertIsNotNone(match)
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group(1))).strip()
        self.assertEqual(label, "Profit and production")
        self.assertLess(nav.index(f'href="{URL}"'), nav.index(f'href="{reverse("reports:index")}"'))
        page = self.get().content.decode()
        heading = re.search(r"<h1[^>]*>(.*?)</h1>", page, flags=re.DOTALL).group(1).strip()
        self.assertEqual(heading, label)
        self.assertIn(f'href="{URL}" aria-current="page"', page)
