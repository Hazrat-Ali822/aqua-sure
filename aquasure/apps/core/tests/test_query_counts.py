"""List screens and reports run a fixed number of queries, however many rows they show
(Sprint 6 performance testing: no per-row queries)."""

import uuid
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Unit, UnitType
from apps.core.tests import factories
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput
from apps.sales.services import InvoiceLine, post_counter_sale

D = Decimal
TODAY = timezone.localdate()
PAGES = (
    ("inventory:balance_list", {}),
    ("inventory:movement_list", {}),
    ("sales:invoice_list", {}),
    ("payments:payment_list", {}),
    ("payments:account_list", {}),
    ("accounting:journal_list", {}),
    ("accounting:trial_balance", {}),
    ("reports:sales", {"group_by": "product"}),
    ("reports:sales", {"group_by": "customer"}),
    ("reports:receivables", {}),
    ("reports:stock_movement", {}),
)


class QueryCountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="a-long-test-password-1")
        cls.main = factories.warehouse()
        cls.added = 0

    def add_sales(self, count: int) -> None:
        """Each round adds a new product size (with its own unit), a new customer and a sale."""
        for _ in range(count):
            n = self.added = self.added + 1
            unit = Unit.objects.create(
                symbol=f"U{n}", name=f"Unit {n}", unit_type=UnitType.VOLUME, decimal_places=3
            )
            variant = factories.variant(f"SKU-{n}", D(n))
            variant.capacity_unit = unit
            variant.save(update_fields=["capacity_unit"])
            factories.price(variant, "50.00")
            post_adjustment(
                warehouse=self.main,
                lines=[StockLine(variant, qty_in=D("20"), unit_cost=D("10"))],
                user=self.admin,
                movement_date=TODAY,
                reason=AdjustmentReason.OPENING,
            )
            post_counter_sale(
                customer=factories.customer(f"C-{n}", f"Customer {n}", credit_limit=D("100000")),
                warehouse=self.main,
                lines=[InvoiceLine(variant, D("2"))],
                invoice_date=TODAY,
                user=self.admin,
                payment=PaymentInput(D("40"), PaymentMethod.CASH),
                submission_key=uuid.uuid4(),
            )

    def counts(self) -> dict:
        self.client.force_login(self.admin)
        result = {}
        for name, params in PAGES:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse(name), params)
            self.assertEqual(response.status_code, 200, name)
            result[(name, tuple(params.items()))] = len(queries)
        return result

    def test_queries_do_not_grow_with_rows(self):
        self.add_sales(2)
        few = self.counts()
        self.add_sales(5)
        many = self.counts()
        for page, count in few.items():
            with self.subTest(page=page):
                self.assertEqual(many[page], count)
