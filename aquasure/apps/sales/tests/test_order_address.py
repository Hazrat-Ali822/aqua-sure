"""A customer order: choose one of the customer's addresses, or type a new one that is saved for them."""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import SALES_OFFICER
from apps.audit.models import AuditEvent
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.customers.models import CustomerAddress
from apps.sales.forms import SalesOrderForm
from apps.sales.models import SalesOrder

TODAY = timezone.localdate().isoformat()


class OrderDeliveryAddressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=Decimal("5000"))
        cls.other = factories.customer("SHOP-2", "Far Shop")
        cls.saved = CustomerAddress.objects.create(
            customer=cls.shop, label="Shop", address="12 Canal Road", area="Gulberg", city="Lahore"
        )

    def setUp(self):
        self.client.force_login(make_user("officer", SALES_OFFICER))

    def post(self, **changes):
        data = {
            "customer": self.shop.pk,
            "channel": "direct",
            "salesman": "",
            "order_date": TODAY,
            "delivery_address": "",
            "new_delivery_address": "",
            "notes": "",
            **formset_data([{"product_variant": self.bottle.pk, "quantity": "2"}]),
            **changes,
        }
        return self.client.post(reverse("sales:order_create"), data)

    def test_the_form_offers_saved_addresses_and_a_box_for_a_new_one_after_the_dropdown(self):
        response = self.client.get(reverse("sales:order_create"))
        names = list(response.context["form"].fields)
        self.assertEqual(names[names.index("delivery_address") + 1], "new_delivery_address")
        self.assertContains(response, "Or type a new delivery address")
        self.assertContains(response, 'list="address-lines"')
        self.assertIn("12 Canal Road", response.context["suggestions"]["address-lines"])

    def test_a_typed_address_is_saved_for_the_customer_and_used_on_the_order(self):
        response = self.post(new_delivery_address="  7  Lake   View ")
        order = SalesOrder.objects.get()
        self.assertRedirects(response, reverse("sales:order_detail", args=[order.pk]))
        made = CustomerAddress.objects.get(address="7 Lake View")
        self.assertEqual((made.customer, made.label, made.is_default), (self.shop, "Delivery", False))
        self.assertEqual(order.delivery_address, made)
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_id=str(made.pk))
        self.assertEqual(event.details["added_from"], "the sales order form")

    def test_the_customers_own_saved_address_is_reused_not_added_again(self):
        self.post(new_delivery_address="12 canal road")
        self.assertEqual(CustomerAddress.objects.count(), 1)
        self.assertEqual(SalesOrder.objects.get().delivery_address, self.saved)

    def test_an_address_chosen_and_one_typed_is_refused(self):
        response = self.post(delivery_address=self.saved.pk, new_delivery_address="7 Lake View")
        self.assertContains(response, "not both", status_code=400)
        self.assertFalse(SalesOrder.objects.exists())
        self.assertEqual(CustomerAddress.objects.count(), 1)

    def test_nothing_is_added_when_the_rest_of_the_order_is_wrong(self):
        response = self.post(new_delivery_address="7 Lake View", order_date="")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CustomerAddress.objects.count(), 1)

    def test_another_customers_chosen_address_is_still_refused(self):
        stranger = CustomerAddress.objects.create(customer=self.other, label="Home", address="9 Far Road")
        response = self.post(delivery_address=stranger.pk)
        self.assertEqual(response.status_code, 400)

    def test_someone_who_may_not_add_addresses_only_gets_the_list(self):
        self.assertNotIn("new_delivery_address", SalesOrderForm(can_add_address=False).fields)
