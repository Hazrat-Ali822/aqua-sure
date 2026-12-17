import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.http import QueryDict
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import Account
from apps.accounts.roles import OWNER_ADMIN
from apps.core.periods import PeriodForm, period_links
from apps.core.tests.helpers import make_user, sync_roles
from apps.expenses.models import Expense, ExpenseCategory, PaymentMode


class PeriodTests(SimpleTestCase):
    def test_seven_days_counts_today(self):
        today = timezone.localdate()
        links = period_links(QueryDict("q=ali&page=3"), (today - timedelta(days=6), today), all_dates=True)
        current = [link for link in links if link["current"]]
        self.assertEqual([link["label"] for link in current], ["7 days"])
        self.assertIn("q=ali", current[0]["url"])
        self.assertNotIn("page", current[0]["url"])
        self.assertEqual(links[0]["url"], "?q=ali")

    def test_a_bad_date_is_left_out_and_reversed_dates_are_swapped(self):
        self.assertEqual(PeriodForm({"start": "abc", "end": "2026-01-05"}).dates(), (None, date(2026, 1, 5)))
        self.assertEqual(
            PeriodForm({"start": "2026-02-01", "end": "2026-01-01"}).dates(),
            (date(2026, 1, 1), date(2026, 2, 1)),
        )


class AccountingPeriodLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user(f"owner{uuid.uuid4().hex[:4]}", OWNER_ADMIN)

    def test_profit_and_loss_has_quick_periods_and_balance_sheet_does_not(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("accounting:profit_loss")), "30 days")
        self.assertNotContains(self.client.get(reverse("accounting:balance_sheet")), "30 days")


class ListDateTests(TestCase):
    """Every dated list takes the same choices; each is opened with a range, so a wrong field name fails."""

    DATED = (
        "accounting:journal_list",
        "commission:calculation_list",
        "containers:transaction_list",
        "expenses:expense_list",
        "payments:payment_list",
        "payments:supplier_payment_list",
        "payroll:advance_list",
        "payroll:period_list",
        "payroll:payroll_list",
        "production:batch_list",
        "purchases:purchase_list",
        "purchases:receipt_list",
        "purchases:purchase_history",
        "route_sales:load_list",
        "route_sales:drop_list",
        "route_sales:shortage_list",
        "sales:order_list",
        "sales:invoice_list",
        "sales:return_list",
        "inventory:movement_list",
    )

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)

    def test_every_dated_list_takes_a_range(self):
        self.client.force_login(self.owner)
        for name in self.DATED:
            with self.subTest(name):
                response = self.client.get(reverse(name), {"start": "2026-01-01", "end": "2026-01-31"})
                self.assertContains(response, "30 days")
                self.assertContains(response, 'value="2026-01-31"')

    def test_the_range_narrows_the_list(self):
        self.client.force_login(self.owner)
        today = timezone.localdate()
        Expense.objects.create(
            category=ExpenseCategory.objects.create(
                code="ELEC", name="Electricity", expense_account=Account.objects.get(code="6400")
            ),
            expense_date=today - timedelta(days=10),
            expense_number="EXP-OLD",
            description="Old bill",
            amount=Decimal("5"),
            payment_mode=PaymentMode.UNPAID,
            created_by=self.owner,
        )
        url = reverse("expenses:expense_list")
        week = {"start": (today - timedelta(days=6)).isoformat(), "end": today.isoformat()}
        self.assertNotContains(self.client.get(url, week), "EXP-OLD")
        self.assertContains(self.client.get(url), "EXP-OLD")
        self.assertContains(self.client.get(url, {"start": "nonsense"}), "EXP-OLD")

    def test_the_pages_with_their_own_layout_take_a_range(self):
        self.client.force_login(self.owner)
        for name in ("audit:event_list", "website_staff:enquiry_list", "containers:pending_list"):
            with self.subTest(name):
                response = self.client.get(reverse(name), {"start": "2026-01-01", "end": "2026-01-31"})
                self.assertContains(response, "30 days")
                self.assertContains(response, 'value="2026-01-31"')
