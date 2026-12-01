"""Journal posting rules: AT-09 (unbalanced journal rejected), AT-10 (posted journal immutable), FR-060."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest import skipUnless

from django.db import connection, transaction
from django.db.utils import DatabaseError
from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import (
    Account,
    AccountingPeriod,
    EntryKind,
    JournalEntry,
    JournalLine,
    PeriodStatus,
    PostingAccount,
    PostingKey,
)
from apps.accounting.services import (
    AccountingError,
    account_for,
    balance,
    close_period,
    credit,
    debit,
    post_journal,
    post_manual_journal,
    reopen_period,
    reverse_journal,
)
from apps.audit.models import AuditEvent
from apps.core.immutable import ImmutableRecordError
from apps.core.tests import factories


def last_month_day() -> date:
    return timezone.localdate().replace(day=1) - timedelta(days=1)


class ChartSeedTests(TestCase):
    def test_every_posting_rule_has_an_account(self):
        mapped = set(PostingAccount.objects.values_list("key", flat=True))
        self.assertEqual(mapped, set(PostingKey.values))

    def test_control_and_stock_accounts_are_system_controlled(self):
        for key in ("accounts_receivable", "accounts_payable", "finished_goods_inventory", "salesman_cash"):
            self.assertTrue(account_for(key).system_controlled, key)
        self.assertFalse(account_for("cash_in_hand").system_controlled)


class PostJournalTests(TestCase):
    def setUp(self):
        self.user = factories.user()
        self.cash = account_for("cash_in_hand")
        self.capital = Account.objects.get(code="3100")
        self.today = timezone.localdate()

    def post(self, lines, **kwargs):
        return post_journal(
            entry_date=kwargs.pop("entry_date", self.today),
            description="Test",
            lines=lines,
            user=self.user,
            **kwargs,
        )

    def test_balanced_entry_posts_with_a_number_and_monthly_period(self):
        entry = self.post([debit(self.cash, Decimal("1000")), credit(self.capital, Decimal("1000"))])
        self.assertEqual(entry.entry_number, "JE-000001")
        self.assertEqual(entry.total_amount, Decimal("1000.00"))
        self.assertEqual(entry.period.start_date, self.today.replace(day=1))
        self.assertEqual(balance(self.cash), Decimal("1000.00"))
        self.assertEqual(balance(self.capital), Decimal("1000.00"))

    def test_unbalanced_entry_is_rejected_and_nothing_is_saved(self):
        """AT-09."""
        with self.assertRaisesMessage(AccountingError, "must be equal"):
            self.post([debit(self.cash, Decimal("1000")), credit(self.capital, Decimal("999.99"))])
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(JournalLine.objects.exists())

    def test_amounts_are_rounded_to_paisa_before_the_balance_check(self):
        entry = self.post([debit(self.cash, Decimal("10.004")), credit(self.capital, Decimal("10.001"))])
        self.assertEqual(entry.total_amount, Decimal("10.00"))

    def test_line_cannot_be_both_debit_and_credit_or_negative(self):
        from apps.accounting.services import Line

        with self.assertRaises(AccountingError):
            self.post([Line(self.cash, debit=Decimal("5"), credit=Decimal("5"))])
        with self.assertRaises(AccountingError):
            self.post([debit(self.cash, Decimal("-5")), credit(self.capital, Decimal("-5"))])

    def test_all_zero_system_entry_posts_nothing(self):
        self.assertIsNone(self.post([debit(self.cash, Decimal("0")), credit(self.capital, Decimal("0"))]))

    def test_posting_key_prevents_a_duplicate_entry(self):
        lines = [debit(self.cash, Decimal("50")), credit(self.capital, Decimal("50"))]
        first = self.post(lines, posting_key="test:1")
        second = self.post(lines, posting_key="test:1")
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(JournalEntry.objects.count(), 1)

    def test_control_account_needs_the_right_party(self):
        receivable = account_for("accounts_receivable")
        revenue = account_for("sales_revenue")
        with self.assertRaisesMessage(AccountingError, "sub-ledger"):
            self.post([debit(receivable, Decimal("100")), credit(revenue, Decimal("100"))])
        with self.assertRaisesMessage(AccountingError, "does not keep"):
            self.post(
                [
                    debit(receivable, Decimal("100"), party=factories.supplier()),
                    credit(revenue, Decimal("100")),
                ]
            )
        customer = factories.customer()
        entry = self.post(
            [debit(receivable, Decimal("100"), party=customer), credit(revenue, Decimal("100"))]
        )
        self.assertEqual(entry.lines.get(account=receivable).customer, customer)
        self.assertEqual(balance(receivable, party=customer), Decimal("100.00"))

    def test_inactive_account_is_rejected(self):
        self.capital.active = False
        self.capital.save()
        with self.assertRaisesMessage(AccountingError, "inactive"):
            self.post([debit(self.cash, Decimal("1")), credit(self.capital, Decimal("1"))])

    def test_manual_journal_cannot_touch_system_controlled_accounts(self):
        with self.assertRaisesMessage(AccountingError, "manual journal"):
            post_manual_journal(
                entry_date=self.today,
                description="Try to move stock value",
                lines=[
                    debit(account_for("finished_goods_inventory"), Decimal("10")),
                    credit(self.capital, Decimal("10")),
                ],
                user=self.user,
            )

    def test_manual_journal_is_audited_and_resubmission_posts_once(self):
        key = uuid.uuid4()
        lines = [debit(self.cash, Decimal("500")), credit(self.capital, Decimal("500"))]
        first = post_manual_journal(
            entry_date=self.today, description="Capital", lines=lines, user=self.user, submission_key=key
        )
        second = post_manual_journal(
            entry_date=self.today, description="Capital", lines=lines, user=self.user, submission_key=key
        )
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.kind, EntryKind.MANUAL)
        self.assertEqual(
            AuditEvent.objects.filter(
                action=AuditEvent.Action.RECORD_POSTED, object_id=str(first.pk)
            ).count(),
            1,
        )


class ImmutabilityAndReversalTests(TestCase):
    """AT-10: posted journals cannot be edited or deleted; a reversal corrects them."""

    def setUp(self):
        self.user = factories.user()
        self.cash = account_for("cash_in_hand")
        self.capital = Account.objects.get(code="3100")
        self.entry = post_manual_journal(
            entry_date=timezone.localdate(),
            description="Capital introduced",
            lines=[debit(self.cash, Decimal("2000")), credit(self.capital, Decimal("2000"))],
            user=self.user,
        )

    def test_posted_entry_and_lines_cannot_change(self):
        with self.assertRaises(ImmutableRecordError):
            self.entry.description = "Changed"
            self.entry.save()
        with self.assertRaises(ImmutableRecordError):
            self.entry.delete()
        with self.assertRaises(ImmutableRecordError):
            JournalLine.objects.filter(entry=self.entry).update(debit=Decimal("1"))

    def test_reversal_posts_the_opposite_and_links_the_original(self):
        reversal = reverse_journal(
            self.entry, reversal_date=timezone.localdate(), reason="Entered twice", user=self.user
        )
        self.assertEqual(reversal.reversal_of, self.entry)
        self.assertEqual(balance(self.cash), Decimal("0.00"))
        self.assertEqual(balance(self.capital), Decimal("0.00"))
        self.assertTrue(
            AuditEvent.objects.filter(
                action=AuditEvent.Action.RECORD_REVERSED, object_id=str(self.entry.pk)
            ).exists()
        )

    def test_entry_reverses_once_and_a_reversal_is_not_reversed(self):
        reversal = reverse_journal(self.entry, reversal_date=timezone.localdate(), reason="x", user=self.user)
        with self.assertRaisesMessage(AccountingError, "already been reversed"):
            reverse_journal(self.entry, reversal_date=timezone.localdate(), reason="x", user=self.user)
        with self.assertRaisesMessage(AccountingError, "cannot itself be reversed"):
            reverse_journal(reversal, reversal_date=timezone.localdate(), reason="x", user=self.user)

    def test_reversal_needs_a_reason(self):
        with self.assertRaisesMessage(AccountingError, "reason"):
            reverse_journal(self.entry, reversal_date=timezone.localdate(), reason=" ", user=self.user)

    def test_system_entries_are_not_reversed_here(self):
        system_entry = post_journal(
            entry_date=timezone.localdate(),
            description="Document",
            lines=[debit(self.cash, Decimal("1")), credit(self.capital, Decimal("1"))],
            user=self.user,
        )
        with self.assertRaisesMessage(AccountingError, "corrected through the document"):
            reverse_journal(system_entry, reversal_date=timezone.localdate(), reason="x", user=self.user)

    @skipUnless(connection.vendor == "postgresql", "The append-only trigger exists on PostgreSQL only.")
    def test_database_trigger_blocks_raw_updates(self):
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("UPDATE accounting_journalline SET debit = 1 WHERE entry_id = %s", [self.entry.pk])


class PeriodTests(TestCase):
    def setUp(self):
        self.user = factories.user()
        self.cash = account_for("cash_in_hand")
        self.capital = Account.objects.get(code="3100")
        self.day = last_month_day()

    def post(self, day):
        return post_journal(
            entry_date=day,
            description="Test",
            lines=[debit(self.cash, Decimal("10")), credit(self.capital, Decimal("10"))],
            user=self.user,
        )

    def test_closed_period_rejects_postings_until_reopened(self):
        period = self.post(self.day).period
        close_period(period, user=self.user)
        period.refresh_from_db()
        self.assertEqual(period.status, PeriodStatus.CLOSED)
        with self.assertRaisesMessage(AccountingError, "closed"):
            self.post(self.day)
        reopen_period(period, user=self.user, reason="Late supplier receipt")
        self.post(self.day)
        self.assertEqual(JournalEntry.objects.filter(period=period).count(), 2)
        self.assertTrue(
            AuditEvent.objects.filter(
                action=AuditEvent.Action.RECORD_UPDATED, object_id=str(period.pk)
            ).exists()
        )

    def test_current_month_cannot_be_closed_yet(self):
        period = self.post(timezone.localdate()).period
        with self.assertRaisesMessage(AccountingError, "after it ends"):
            close_period(period, user=self.user)

    def test_reopen_needs_a_reason(self):
        period = self.post(self.day).period
        close_period(period, user=self.user)
        with self.assertRaisesMessage(AccountingError, "reason"):
            reopen_period(period, user=self.user, reason="")

    def test_periods_are_calendar_months(self):
        period = self.post(date(2026, 2, 14)).period
        self.assertEqual((period.start_date, period.end_date), (date(2026, 2, 1), date(2026, 2, 28)))
        self.assertEqual(AccountingPeriod.objects.get(name="2026-02"), period)

    def test_nothing_posts_before_a_closed_month(self):
        """Review finding: with last month closed, an older date must not open and post."""
        period = self.post(self.day).period
        close_period(period, user=self.user)
        two_months_ago = period.start_date - timedelta(days=1)
        with self.assertRaisesMessage(AccountingError, "closed up to"):
            self.post(two_months_ago)
        self.assertFalse(AccountingPeriod.objects.filter(start_date=two_months_ago.replace(day=1)).exists())

    def test_months_close_in_order_and_reopen_from_the_latest(self):
        older = self.post(self.day.replace(day=1) - timedelta(days=1)).period
        newer = self.post(self.day).period
        with self.assertRaisesMessage(AccountingError, f"Close {older.name} first"):
            close_period(newer, user=self.user)
        close_period(older, user=self.user)
        close_period(newer, user=self.user)
        with self.assertRaisesMessage(AccountingError, f"Reopen {newer.name} first"):
            reopen_period(older, user=self.user, reason="Correction")
        reopen_period(newer, user=self.user, reason="Correction")
        reopen_period(older, user=self.user, reason="Correction")


class CheckLedgerCommandTests(TestCase):
    def test_reports_success_and_fails_on_a_difference(self):
        from io import StringIO

        from django.core.management import CommandError, call_command

        out = StringIO()
        call_command("check_ledger", stdout=out)
        self.assertIn("All accounts reconcile.", out.getvalue())
        # A stock balance changed without its journal is exactly what the check must catch.
        user = factories.user()
        from apps.inventory.models import MovementType
        from apps.inventory.services import StockLine, post_movement

        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=factories.warehouse(),
            lines=[StockLine(factories.variant(), qty_in=Decimal("1"), unit_cost=Decimal("10"))],
            user=user,
        )
        with self.assertRaisesMessage(CommandError, "Finished goods inventory"):
            call_command("check_ledger", stdout=StringIO())
