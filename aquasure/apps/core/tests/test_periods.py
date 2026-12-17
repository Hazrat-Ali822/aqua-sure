import uuid
from datetime import date, timedelta

from django.http import QueryDict
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import OWNER_ADMIN
from apps.core.periods import PeriodForm, period_links
from apps.core.tests.helpers import make_user, sync_roles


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
