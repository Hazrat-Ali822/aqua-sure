"""A walk-in takes no bottle away without a name and a phone number."""

import uuid

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.containers.services import customer_holding
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.customers.models import WALK_IN, Customer
from apps.inventory.services import StockLine, post_adjustment
from apps.sales.models import SalesInvoice

TODAY = timezone.localdate()


class WalkInBottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.main = factories.warehouse(is_default=True)
        cls.big = factories.returnable_variant()
        cls.bottles = cls.big.container_type
        factories.price(cls.big, "200")
        cls.walk_in = factories.customer("WALK", "Walk-in", customer_type=WALK_IN)
        post_adjustment(
            warehouse=cls.main,
            lines=[StockLine(item=cls.big, qty_in=20, unit_cost=80)],
            user=cls.owner,
            movement_date=TODAY,
            reason="Opening stock",
        )

    def sell(self, **extra):
        self.client.force_login(self.owner)
        data = {
            "customer": self.walk_in.pk,
            "warehouse": self.main.pk,
            "invoice_date": TODAY.isoformat(),
            "amount_received": "400",
            "method": "cash",
            "submission_key": str(uuid.uuid4()),
            **formset_data([{"product_variant": self.big.pk, "quantity": "2"}]),
            **extra,
        }
        return self.client.post(reverse("sales:invoice_create"), data)

    def test_refused_without_a_name_and_nothing_is_saved(self):
        response = self.sell()
        self.assertContains(response, "would leave with a walk-in", status_code=400)
        self.assertFalse(SalesInvoice.objects.exists())

    def test_a_swap_needs_no_name(self):
        # The walk-in brings two empties that were recorded on them before this rule.
        from apps.containers.services import adjust_holding

        adjust_holding(
            customer=self.walk_in,
            container_type=self.bottles,
            transaction_type="adjustment_in",
            quantity=2,
            reason="opening",
            transaction_date=TODAY,
            user=self.owner,
            submission_key=uuid.uuid4(),
        )
        self.sell(**{f"empties_{self.bottles.pk}": "2"})
        self.assertEqual(SalesInvoice.objects.get().customer, self.walk_in)

    def test_a_name_and_phone_make_the_customer_and_the_phone_finds_them_again(self):
        self.sell(new_name="Ahmed", new_phone="03001234567")
        buyer = Customer.objects.get(phone="03001234567")
        self.assertEqual(SalesInvoice.objects.get().customer, buyer)
        self.assertEqual(customer_holding(buyer, self.bottles), 2)
        self.sell(new_name="Ahmed", new_phone="03001234567")
        self.assertEqual(Customer.objects.filter(phone="03001234567").count(), 1)

    def test_the_saved_sale_offers_receive_empties(self):
        self.sell(new_name="Ahmed", new_phone="03001234567")
        invoice = SalesInvoice.objects.get()
        issue = invoice.container_transactions.get()
        page = self.client.get(reverse("sales:invoice_detail", args=[invoice.pk]))
        self.assertContains(page, reverse("containers:receive", args=[issue.pk]))
