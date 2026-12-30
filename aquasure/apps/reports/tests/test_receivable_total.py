"""The shared receivables total agrees with the receivables ageing report."""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import AUDITOR
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, customer_balance, record_payment
from apps.reports.queries import total_receivable
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, post_counter_sale, post_return

D = Decimal
TODAY = timezone.localdate()


class TotalReceivableTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.auditor = make_user("auditor", AUDITOR)

    def test_total_receivable_is_zero_with_no_data(self):
        self.assertEqual(total_receivable(), D("0.00"))

    def test_total_receivable_matches_report_summary(self):
        warehouse = factories.warehouse()
        bottle = factories.returnable_variant()
        factories.price(bottle, "100.00")
        post_adjustment(
            warehouse=warehouse,
            lines=[StockLine(bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=self.auditor,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        customer_a = factories.customer("A", "Customer A", credit_limit=D("100000"))
        customer_b = factories.customer("B", "Customer B", credit_limit=D("100000"))
        invoice = post_counter_sale(
            customer=customer_a,
            warehouse=warehouse,
            lines=[InvoiceLine(bottle, D("10"))],
            invoice_date=TODAY,
            user=self.auditor,
            payment=None,
            submission_key=uuid.uuid4(),
        )
        record_payment(
            customer=customer_a,
            payment=PaymentInput(D("300"), PaymentMethod.CASH),
            payment_date=TODAY,
            user=self.auditor,
            allocations=[(invoice, D("300"))],
        )
        record_payment(
            customer=customer_b,
            payment=PaymentInput(D("50"), PaymentMethod.CASH),
            payment_date=TODAY,
            user=self.auditor,
        )
        # 1,000 invoiced - 300 allocated = 700 open, less 50 of unapplied credit.
        self.assertEqual(total_receivable(), D("650.00"))
        # Each customer's own balance (the ledger) adds up to the same total on every screen.
        self.assertEqual(customer_balance(customer_a), D("700.00"))
        self.assertEqual(customer_balance(customer_b), D("-50.00"))
        self.assertEqual(customer_balance(customer_a) + customer_balance(customer_b), total_receivable())
        self.client.force_login(self.auditor)
        response = self.client.get(reverse("reports:receivables"))
        self.assertContains(response, "PKR 650.00")

    def test_unapplied_return_credit_reduces_the_total_and_matches_the_report(self):
        warehouse = factories.warehouse()
        bottle = factories.returnable_variant()
        factories.price(bottle, "100.00")
        post_adjustment(
            warehouse=warehouse,
            lines=[StockLine(bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=self.auditor,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        customer = factories.customer("A", "Customer A", credit_limit=D("100000"))
        paid_sale = post_counter_sale(
            customer=customer,
            warehouse=warehouse,
            lines=[InvoiceLine(bottle, D("10"))],
            invoice_date=TODAY,
            user=self.auditor,
            payment=PaymentInput(D("1000"), PaymentMethod.CASH),
            submission_key=uuid.uuid4(),
        )
        # The invoice is fully paid, so the 200 return credit has nothing to settle and stays unapplied.
        post_return(
            paid_sale,
            lines=[ReturnLine(paid_sale.items.get(), D("2"), ReturnCondition.GOOD, warehouse)],
            return_date=TODAY,
            reason="Leaking seal",
            user=self.auditor,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(total_receivable(), D("-200.00"))
        self.client.force_login(self.auditor)
        response = self.client.get(reverse("reports:receivables"))
        self.assertContains(response, "PKR -200.00")
