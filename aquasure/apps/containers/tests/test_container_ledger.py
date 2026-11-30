"""Customer container ledger (FR-043 to FR-046, AT-07)."""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.containers.models import ContainerAdjustmentReason, ContainerTransaction, ContainerTransactionType
from apps.containers.services import (
    ContainerEntry,
    ContainerError,
    adjust_holding,
    customer_holding,
    post_container_transactions,
)
from apps.core.immutable import ImmutableRecordError
from apps.core.tests import factories
from apps.inventory.models import StockBalance

TODAY = timezone.localdate()


class ContainerLedgerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.customer = factories.customer()
        cls.bottles = factories.container_type()

    def post(self, transaction_type, quantity):
        return post_container_transactions(
            customer=self.customer,
            entries=[ContainerEntry(self.bottles, transaction_type, quantity)],
            transaction_date=TODAY,
            user=self.user,
        )

    def test_issue_and_return_update_the_holding_independently_of_water_stock(self):
        """AT-07."""
        self.post(ContainerTransactionType.ISSUE, 5)
        (returned,) = self.post(ContainerTransactionType.RETURN, 3)
        self.assertEqual(customer_holding(self.customer, self.bottles), 2)
        self.assertEqual(returned.balance_after, 2)
        self.assertFalse(StockBalance.objects.exists())

    def test_holding_cannot_go_negative(self):
        self.post(ContainerTransactionType.ISSUE, 1)
        with self.assertRaisesMessage(ContainerError, "holds 1"):
            self.post(ContainerTransactionType.RETURN, 2)
        self.assertEqual(ContainerTransaction.objects.count(), 1)

    def test_whole_positive_quantities_only(self):
        for quantity in (0, -1, Decimal("1.5")):
            with self.assertRaises(ContainerError):
                self.post(ContainerTransactionType.ISSUE, quantity)

    def test_adjustment_needs_a_reason_and_posts_once_per_submission(self):
        key = uuid.uuid4()
        for _ in range(2):
            adjust_holding(
                customer=self.customer,
                container_type=self.bottles,
                transaction_type=ContainerTransactionType.ADJUSTMENT_IN,
                quantity=4,
                reason=ContainerAdjustmentReason.OPENING,
                transaction_date=TODAY,
                user=self.user,
                submission_key=key,
            )
        self.assertEqual(customer_holding(self.customer, self.bottles), 4)
        with self.assertRaises(ContainerError):
            self.post(ContainerTransactionType.ADJUSTMENT_OUT, 1)

    def test_posted_transactions_are_immutable(self):
        (record,) = self.post(ContainerTransactionType.ISSUE, 1)
        with self.assertRaises(ImmutableRecordError):
            record.save()
