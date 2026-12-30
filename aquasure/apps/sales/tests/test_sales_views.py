"""Sales, payment and container screens: permissions and the main posting flows."""

import uuid
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import ACCOUNTANT, OWNER_ADMIN, SALES_OFFICER, SALESMAN
from apps.containers.services import customer_holding
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import MovementType, StockBalance
from apps.inventory.services import StockLine, post_movement
from apps.payments.models import CustomerPayment
from apps.sales.models import OrderStatus, SalesChannel, SalesInvoice, SalesOrder, SalesReturn

D = Decimal
TODAY = timezone.localdate().isoformat()


class SalesViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.officer = make_user("officer", SALES_OFFICER)
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.salesman = make_user("salesman", SALESMAN)
        cls.main = factories.warehouse(is_default=True)
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=cls.owner,
        )
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=D("5000"))

    def login(self, user):
        self.client.force_login(user)

    def counter_sale(self, user=None, **overrides):
        self.login(user or self.officer)
        data = {
            "customer": self.shop.pk,
            "warehouse": self.main.pk,
            "invoice_date": TODAY,
            "amount_received": "",
            "method": "cash",
            "reference": "",
            "notes": "",
            "submission_key": str(uuid.uuid4()),
            f"empties_{self.bottle.container_type_id}": "",
            **formset_data(
                [
                    {"product_variant": self.bottle.pk, "quantity": "10"},
                    {"product_variant": "", "quantity": ""},
                ]
            ),
        }
        data.update(overrides)
        return self.client.post(reverse("sales:invoice_create"), data)

    def test_pages_open_for_the_owner(self):
        self.login(self.owner)
        for name in (
            "sales:order_list",
            "sales:order_create",
            "sales:invoice_list",
            "sales:invoice_create",
            "sales:return_list",
            "payments:payment_list",
            "payments:payment_create",
            "payments:account_list",
            "containers:holding_list",
            "containers:transaction_list",
            "containers:adjustment_create",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_salesman_cannot_make_counter_sales_or_take_orders(self):
        self.login(self.salesman)
        self.assertEqual(self.client.get(reverse("sales:invoice_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("sales:order_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("payments:payment_create")).status_code, 403)

    def test_counter_sale_posts_invoice_and_payment(self):
        response = self.counter_sale(
            amount_received="400", **{f"empties_{self.bottle.container_type_id}": "0"}
        )
        invoice = SalesInvoice.objects.get()
        self.assertRedirects(response, reverse("sales:invoice_detail", args=[invoice.pk]))
        self.assertEqual(invoice.balance_due, D("600.00"))
        self.assertEqual(CustomerPayment.objects.get().amount, D("400.00"))
        self.assertEqual(StockBalance.objects.get(warehouse=self.main).quantity_on_hand, D("90"))
        self.assertEqual(customer_holding(self.shop, self.bottle.container_type), 10)

    def test_sale_pages_use_plain_words(self):
        self.login(self.officer)
        form_page = self.client.get(reverse("sales:invoice_create"))
        self.assertContains(
            form_page,
            'class="account-link topbar-back" href="' + reverse("sales:invoice_list") + '">&larr; Sales</a>',
        )
        self.assertNotContains(form_page, "Sales invoices")
        response = self.counter_sale(user=self.owner)
        invoice = SalesInvoice.objects.get()
        detail = self.client.get(response.url)
        self.assertIn(f"Sale saved ({invoice.invoice_number}).", [str(m) for m in detail.context["messages"]])
        self.assertContains(
            detail,
            'class="account-link topbar-back" href="' + reverse("sales:invoice_list") + '">&larr; Sales</a>',
        )
        for text in ("Sale date", "Sold from godown", "Cost of these bottles"):
            self.assertContains(detail, text)
        for text in ("Invoice date", "Goods left from", "Cost of goods", "Invoices<"):
            self.assertNotContains(detail, text)

    def test_counter_sale_errors_are_shown_without_posting(self):
        response = self.counter_sale(amount_received="100", method="mobile_wallet")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "transaction ID", status_code=400)
        self.shop.credit_limit = D("0")
        self.shop.save()
        response = self.counter_sale()
        self.assertContains(response, "Credit limit exceeded", status_code=400)
        self.assertFalse(SalesInvoice.objects.exists())

    def test_cost_is_shown_only_to_roles_that_see_stock_costs(self):
        self.counter_sale()
        url = reverse("sales:invoice_detail", args=[SalesInvoice.objects.get().pk])
        self.assertContains(self.client.get(url), "Balance due")
        self.assertNotContains(self.client.get(url), "Cost of these bottles")
        self.login(self.accountant)
        self.assertContains(self.client.get(url), "Cost of these bottles")

    def sale_page(self, user, **overrides):
        self.counter_sale(user=user, **overrides)
        invoice = SalesInvoice.objects.get()
        return self.client.get(reverse("sales:invoice_detail", args=[invoice.pk]))

    def test_sale_page_shows_the_steps_and_what_to_do_next(self):
        page = self.sale_page(
            self.owner, amount_received="400", **{f"empties_{self.bottle.container_type_id}": "0"}
        )
        states = {step.label: step.state for step in page.context["flow_steps"]}
        self.assertEqual(
            states, {"Sale saved": "done", "Money received": "now", "Empty bottles back": "later"}
        )
        self.assertContains(page, "The customer owes PKR 600.00")
        self.assertContains(page, "10 empty bottle(s) are still with the customer")

    def test_money_and_empties_are_taken_on_the_sale_page(self):
        page = self.sale_page(
            self.owner, amount_received="400", **{f"empties_{self.bottle.container_type_id}": "0"}
        )
        invoice = SalesInvoice.objects.get()
        detail = reverse("sales:invoice_detail", args=[invoice.pk])
        self.assertContains(page, 'id="money-received"')
        self.assertContains(page, 'id="empty-bottles"')
        money_form = page.context["inline_forms"][0].form
        self.assertEqual(money_form["amount"].value(), D("600.00"))
        response = self.client.post(
            f"{reverse('payments:payment_create')}?customer={self.shop.pk}",
            {
                "payment_date": TODAY,
                "amount": "600",
                "method": "cash",
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
                f"apply_{invoice.pk}": "600",
                "next": detail,
            },
        )
        self.assertRedirects(response, detail)
        invoice.refresh_from_db()
        self.assertEqual(invoice.balance_due, D("0.00"))
        empties = self.client.get(detail).context["inline_forms"][0]
        response = self.client.post(
            empties.action_url,
            {
                "quantity": "10",
                "transaction_date": TODAY,
                "submission_key": str(uuid.uuid4()),
                "next": detail,
            },
        )
        self.assertRedirects(response, detail)
        self.assertEqual(self.client.get(detail).context["inline_forms"], [])

    def test_a_settled_sale_says_nothing_more_to_do(self):
        page = self.sale_page(
            self.owner, amount_received="1000", **{f"empties_{self.bottle.container_type_id}": "10"}
        )
        self.assertTrue(all(step.state == "done" for step in page.context["flow_steps"]))
        self.assertContains(page, "Paid in full. Nothing more to do.")

    def test_someone_who_cannot_take_empties_sees_no_empties_step(self):
        self.counter_sale(amount_received="400")
        self.login(self.accountant)
        page = self.client.get(reverse("sales:invoice_detail", args=[SalesInvoice.objects.get().pk]))
        labels = [step.label for step in page.context["flow_steps"]]
        self.assertEqual(labels, ["Sale saved", "Money received"])
        self.assertNotContains(page, "empty bottle(s)")

    def test_a_confirmed_order_points_to_putting_it_on_a_load(self):
        self.login(self.officer)
        self.client.post(reverse("sales:order_create"), self.order_data())
        order = SalesOrder.objects.get()
        page = self.client.get(reverse("sales:order_detail", args=[order.pk]))
        self.assertEqual(
            [step.state for step in page.context["flow_steps"]], ["done", "done", "now", "later"]
        )
        self.assertContains(page, "Press Put on a load")

    def test_customer_page_says_how_much_is_owed(self):
        self.counter_sale()
        self.login(self.owner)
        page = self.client.get(reverse("payments:account_detail", args=[self.shop.pk]))
        self.assertContains(page, "This customer owes PKR 1,000.00 on 1 open sale(s). Press Money received.")

    def test_printable_bill_shows_the_sale_and_what_is_still_to_pay(self):
        self.counter_sale(amount_received="400")
        invoice = SalesInvoice.objects.get()
        detail = self.client.get(reverse("sales:invoice_detail", args=[invoice.pk]))
        print_url = reverse("sales:invoice_print", args=[invoice.pk])
        self.assertContains(detail, f'href="{print_url}"')
        response = self.client.get(print_url)
        self.assertContains(response, invoice.invoice_number)
        self.assertContains(response, "Corner Shop")
        for text in ("PKR 1,000.00", "PKR 400.00", "PKR 600.00", "Still to pay", "data-print"):
            self.assertContains(response, text)
        self.assertNotContains(response, "<script>")

    def test_printable_bill_needs_permission_to_see_sales(self):
        self.counter_sale()
        print_url = reverse("sales:invoice_print", args=[SalesInvoice.objects.get().pk])
        self.client.logout()
        self.assertEqual(self.client.get(print_url).status_code, 302)
        self.login(make_user("nobody"))
        self.assertEqual(self.client.get(print_url).status_code, 403)

    def test_new_sale_form_shows_todays_prices_for_the_running_total(self):
        self.login(self.officer)
        response = self.client.get(reverse("sales:invoice_create"))
        table = response.context["price_table"]
        self.assertEqual(table["general"]["retail"][str(self.bottle.pk)], "100.00")
        self.assertEqual(table["customers"][str(self.shop.pk)], self.shop.price_type)
        self.assertContains(response, 'id="price-table"')
        self.assertContains(response, "Choose a customer")
        self.assertNotContains(response, "---------")
        self.assertContains(response, "Add another item")

    def order_data(self, quantity="12"):
        return {
            "customer": self.shop.pk,
            "channel": "direct",
            "salesman": "",
            "order_date": TODAY,
            "delivery_address": "",
            "notes": "",
            **formset_data([{"product_variant": self.bottle.pk, "quantity": quantity}]),
        }

    def test_new_order_is_confirmed_when_saved(self):
        self.login(self.officer)
        response = self.client.post(reverse("sales:order_create"), self.order_data())
        order = SalesOrder.objects.get()
        self.assertRedirects(response, reverse("sales:order_detail", args=[order.pk]))
        self.assertEqual(order.total, D("1200.00"))
        self.assertEqual(order.status, OrderStatus.CONFIRMED)
        self.assertEqual(order.confirmed_by, self.officer)
        detail = self.client.get(reverse("sales:order_detail", args=[order.pk]))
        self.assertNotContains(detail, "Confirm order")

    def test_order_channel_follows_the_salesman(self):
        self.login(self.officer)
        self.assertNotContains(self.client.get(reverse("sales:order_create")), "Channel")
        self.client.post(reverse("sales:order_create"), self.order_data())
        self.assertEqual(SalesOrder.objects.get().channel, SalesChannel.DIRECT)
        salesman = factories.employee("EMP-9", "Order Salesman")
        data = {**self.order_data(), "salesman": salesman.pk}
        self.client.post(reverse("sales:order_create"), data)
        self.assertEqual(SalesOrder.objects.get(salesman=salesman).channel, SalesChannel.SALESMAN)

    def test_confirmed_order_can_be_edited_until_it_is_on_a_load(self):
        self.login(self.officer)
        self.client.post(reverse("sales:order_create"), self.order_data())
        order = SalesOrder.objects.get()
        url = reverse("sales:order_update", args=[order.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        item = order.items.get()
        data = {
            **self.order_data(),
            **formset_data(
                [{"id": item.pk, "order": order.pk, "product_variant": self.bottle.pk, "quantity": "20"}],
                initial=1,
            ),
        }
        self.assertRedirects(self.client.post(url, data), reverse("sales:order_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.CONFIRMED)
        self.assertEqual(order.total, D("2000.00"))

    def test_a_person_who_can_only_add_orders_leaves_them_as_drafts(self):
        adder = make_user("adder", SALES_OFFICER)
        adder.groups.clear()
        adder.user_permissions.add(Permission.objects.get(codename="add_salesorder"))
        self.login(adder)
        self.client.post(reverse("sales:order_create"), self.order_data())
        self.assertEqual(SalesOrder.objects.get().status, OrderStatus.DRAFT)

    def test_start_selling_offers_only_what_the_person_may_do(self):
        url = reverse("sales:home")
        self.login(self.officer)
        page = self.client.get(url)
        self.assertContains(page, "Sell now")
        self.assertContains(page, "Book an order")
        self.login(self.accountant)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_order_without_a_price_is_refused(self):
        self.login(self.officer)
        unpriced = factories.variant("AS-6L", D("6"))
        data = {
            "customer": self.shop.pk,
            "channel": "direct",
            "order_date": TODAY,
            **formset_data([{"product_variant": unpriced.pk, "quantity": "1"}]),
        }
        response = self.client.post(reverse("sales:order_create"), data)
        self.assertContains(response, "No retail price", status_code=400)
        self.assertFalse(SalesOrder.objects.exists())

    def test_return_from_the_invoice_screen(self):
        self.counter_sale()
        invoice = SalesInvoice.objects.get()
        item = invoice.items.get()
        self.login(self.accountant)
        url = reverse("sales:return_create", args=[invoice.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(
            url,
            {
                "return_date": TODAY,
                "reason": "Leaking",
                "good_location": self.main.pk,
                "damaged_location": "",
                "submission_key": str(uuid.uuid4()),
                f"good_{item.pk}": "2",
                f"damaged_{item.pk}": "",
            },
        )
        sales_return = SalesReturn.objects.get()
        self.assertRedirects(response, reverse("sales:return_detail", args=[sales_return.pk]))
        invoice.refresh_from_db()
        self.assertEqual(invoice.balance_due, D("800.00"))
        self.login(self.officer)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_payment_flow_with_allocation_and_later_apply(self):
        self.counter_sale()
        invoice = SalesInvoice.objects.get()
        self.login(self.accountant)
        url = f"{reverse('payments:payment_create')}?customer={self.shop.pk}"
        first_page = self.client.get(url)
        self.assertContains(first_page, invoice.invoice_number)
        # What the customer owes on the open bill is filled in already, amount and bill together.
        self.assertEqual(first_page.context["form"].initial["amount"], invoice.balance_due)
        self.assertEqual(first_page.context["form"].initial[f"apply_{invoice.pk}"], invoice.balance_due)
        response = self.client.post(
            url,
            {
                "payment_date": TODAY,
                "amount": "1500",
                "method": "cash",
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
                f"apply_{invoice.pk}": "700",
            },
        )
        payment = CustomerPayment.objects.get()
        self.assertRedirects(response, reverse("payments:payment_detail", args=[payment.pk]))
        self.assertEqual(payment.unapplied_amount, D("800.00"))

        apply_url = reverse("payments:payment_apply", args=[payment.pk])
        # The amount to put towards the open bill comes filled in; nobody types it again.
        form = self.client.get(apply_url).context["form"]
        self.assertEqual(form.initial[f"apply_{invoice.pk}"], D("300.00"))
        stale = {"expected_allocated": "0.00", f"apply_{invoice.pk}": "300"}
        self.assertContains(self.client.post(apply_url, stale), "changed since", status_code=400)
        fresh = {"expected_allocated": "700.00", f"apply_{invoice.pk}": "300"}
        self.assertRedirects(
            self.client.post(apply_url, fresh), reverse("payments:payment_detail", args=[payment.pk])
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.balance_due, D("0"))
        self.assertContains(
            self.client.get(reverse("payments:account_detail", args=[self.shop.pk])), "In credit"
        )

    def test_account_list_shows_balances(self):
        self.counter_sale()
        self.login(self.accountant)
        response = self.client.get(reverse("payments:account_list"))
        self.assertContains(response, "Corner Shop")
        self.assertContains(response, "PKR 1,000.00")

    def test_container_adjustment_is_owner_only(self):
        self.login(self.officer)
        self.assertEqual(self.client.get(reverse("containers:adjustment_create")).status_code, 403)
        self.login(self.owner)
        response = self.client.post(
            reverse("containers:adjustment_create"),
            {
                "customer": self.shop.pk,
                "container_type": self.bottle.container_type_id,
                "transaction_type": "adjustment_in",
                "quantity": "7",
                "reason": "opening",
                "transaction_date": TODAY,
                "notes": "",
                "submission_key": str(uuid.uuid4()),
            },
        )
        self.assertRedirects(response, reverse("containers:transaction_list"))
        self.assertEqual(customer_holding(self.shop, self.bottle.container_type), 7)
