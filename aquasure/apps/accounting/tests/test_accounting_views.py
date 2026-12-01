"""Accounting screens: permissions, manual journals, reversal, periods and reports."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import Account, JournalEntry, PeriodStatus
from apps.accounting.services import account_for, credit, debit, post_journal
from apps.accounts.roles import ACCOUNTANT, AUDITOR, OWNER_ADMIN, SALESMAN
from apps.core.tests.helpers import make_user, sync_roles

D = Decimal
TODAY = timezone.localdate()


class AccountingViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.auditor = make_user("auditor", AUDITOR)
        cls.salesman = make_user("salesman", SALESMAN)
        cls.cash = account_for("cash_in_hand")
        cls.capital = Account.objects.get(code="3100")

    def journal_data(self, *lines, description="Capital introduced"):
        data = {
            "entry_date": TODAY.isoformat(),
            "description": description,
            "submission_key": str(uuid.uuid4()),
        }
        for row, (account, debit_amount, credit_amount) in enumerate(lines, start=1):
            data.update(
                {
                    f"account_{row}": account.pk,
                    f"debit_{row}": debit_amount,
                    f"credit_{row}": credit_amount,
                    f"memo_{row}": "",
                }
            )
        return data

    def test_reports_open_for_finance_roles_only(self):
        names = [
            "accounting:trial_balance",
            "accounting:profit_loss",
            "accounting:balance_sheet",
            "accounting:ledger",
            "accounting:reconciliation",
            "accounting:account_list",
            "accounting:journal_list",
            "accounting:period_list",
            "accounting:posting_rules",
        ]
        for user in (self.owner, self.accountant, self.auditor):
            self.client.force_login(user)
            for name in names:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, (user, name))
        self.client.force_login(self.salesman)
        for name in names:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_manual_journal_posts_and_shows_in_the_trial_balance(self):
        self.client.force_login(self.accountant)
        response = self.client.post(
            reverse("accounting:journal_create"),
            self.journal_data((self.cash, "50000", ""), (self.capital, "", "50000")),
        )
        entry = JournalEntry.objects.get()
        self.assertRedirects(response, reverse("accounting:journal_detail", args=[entry.pk]))
        page = self.client.get(reverse("accounting:trial_balance"))
        self.assertContains(page, "50,000.00", count=4)  # one row each side plus the totals
        ledger = self.client.get(reverse("accounting:ledger"), {"account": self.cash.pk})
        self.assertContains(ledger, entry.entry_number)

    def test_unbalanced_manual_journal_is_rejected(self):
        self.client.force_login(self.accountant)
        response = self.client.post(
            reverse("accounting:journal_create"),
            self.journal_data((self.cash, "100", ""), (self.capital, "", "90")),
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "must be equal", status_code=400)
        self.assertFalse(JournalEntry.objects.exists())

    def test_system_controlled_accounts_are_not_offered(self):
        self.client.force_login(self.accountant)
        response = self.client.get(reverse("accounting:journal_create"))
        receivable = account_for("accounts_receivable")
        self.assertNotContains(response, f'value="{receivable.pk}"')
        forged = self.client.post(
            reverse("accounting:journal_create"),
            self.journal_data((receivable, "100", ""), (self.capital, "", "100")),
        )
        self.assertEqual(forged.status_code, 400)
        self.assertFalse(JournalEntry.objects.exists())

    def test_reverse_from_the_detail_page(self):
        self.client.force_login(self.accountant)
        self.client.post(
            reverse("accounting:journal_create"),
            self.journal_data((self.cash, "700", ""), (self.capital, "", "700")),
        )
        entry = JournalEntry.objects.get()
        self.assertContains(self.client.get(reverse("accounting:journal_detail", args=[entry.pk])), "Reverse")
        self.client.post(reverse("accounting:journal_reverse", args=[entry.pk]), {"reason": "Wrong amount"})
        self.assertTrue(JournalEntry.objects.filter(reversal_of=entry).exists())
        self.client.force_login(self.auditor)
        response = self.client.post(reverse("accounting:journal_reverse", args=[entry.pk]), {"reason": "x"})
        self.assertEqual(response.status_code, 403)

    def test_only_the_owner_reopens_a_closed_period(self):
        last_month = TODAY.replace(day=1) - timedelta(days=1)
        period = post_journal(
            entry_date=last_month,
            description="Test",
            lines=[debit(self.cash, D("1")), credit(self.capital, D("1"))],
            user=self.owner,
        ).period
        self.client.force_login(self.accountant)
        self.client.post(reverse("accounting:period_close", args=[period.pk]))
        period.refresh_from_db()
        self.assertEqual(period.status, PeriodStatus.CLOSED)
        response = self.client.post(
            reverse("accounting:period_reopen", args=[period.pk]), {"reason": "Late bill"}
        )
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.owner)
        self.client.post(reverse("accounting:period_reopen", args=[period.pk]), {"reason": "Late bill"})
        period.refresh_from_db()
        self.assertEqual(period.status, PeriodStatus.OPEN)

    def test_account_used_by_a_posting_rule_stays_active_and_keeps_its_type(self):
        self.client.force_login(self.accountant)
        receivable = account_for("accounts_receivable")
        self.client.post(
            reverse("accounting:account_update", args=[receivable.pk]),
            {"code": receivable.code, "name": "Trade debtors", "account_type": "expense", "description": ""},
        )
        receivable.refresh_from_db()
        self.assertEqual(receivable.name, "Trade debtors")
        self.assertEqual(receivable.account_type, "asset")
        self.assertTrue(receivable.active)

    def test_new_account_can_be_added(self):
        self.client.force_login(self.accountant)
        self.client.post(
            reverse("accounting:account_create"),
            {
                "code": "6950",
                "name": "Bank charges",
                "account_type": "expense",
                "description": "",
                "active": "on",
            },
        )
        self.assertTrue(Account.objects.filter(code="6950", system_controlled=False).exists())

    def test_reconciliation_page_reports_clean_books(self):
        self.client.force_login(self.auditor)
        self.assertContains(self.client.get(reverse("accounting:reconciliation")), "All accounts reconcile")
