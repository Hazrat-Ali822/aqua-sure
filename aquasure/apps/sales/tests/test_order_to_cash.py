"""Order-to-cash at the counter (SRS workflow 6.3; FR-033 to FR-037; AT-03, AT-04, AT-05)."""

import uuid
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from apps.containers.services import customer_holding
from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, WarehouseType
from apps.inventory.services import StockLine, post_movement
from apps.payments.models import CustomerPayment, PaymentMethod
from apps.payments.services import PaymentError, PaymentInput, allocate, customer_balance, record_payment
from apps.sales.models import OrderStatus, ReturnCondition, SalesInvoice, SalesOrder, SalesOrderItem
from apps.sales.services import (
    InvoiceLine,
    ReturnLine,
    SalesError,
    assign_order_number,
    cancel_order,
    confirm_order,
    post_counter_sale,
    post_return,
    price_order_items,
)

D = Decimal
TODAY = timezone.localdate()


def cash(amount):
    return PaymentInput(D(amount), PaymentMethod.CASH)


class SalesTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.bottle = factories.returnable_variant()
        cls.small = factories.variant("AS-1500", D("1.5"))
        factories.price(cls.bottle, "100.00")
        factories.price(cls.small, "50.00")
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[
                StockLine(cls.bottle, qty_in=D("500"), unit_cost=D("40")),
                StockLine(cls.small, qty_in=D("100"), unit_cost=D("20")),
            ],
            user=cls.user,
            reason="opening",
        )
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=D("5000"))
        cls.walk_in = factories.customer(
            "WALK-IN", "Walk-in customer", customer_type="Walk-in (unregistered)"
        )

    def stock(self, variant, warehouse=None):
        return StockBalance.objects.get(warehouse=warehouse or self.main, product_variant=variant)

    def sell(self, customer, lines, payment=None, empties=(), key=None):
        return post_counter_sale(
            customer=customer,
            warehouse=self.main,
            lines=[InvoiceLine(variant, D(qty)) for variant, qty in lines],
            invoice_date=TODAY,
            user=self.user,
            payment=payment,
            empties=empties,
            submission_key=key or uuid.uuid4(),
        )


class CounterSaleTests(SalesTestBase):
    def test_cash_sale_records_payment_separately_and_snapshots_cost(self):
        invoice = self.sell(self.walk_in, [(self.bottle, "10"), (self.small, "2")], payment=cash("1100"))

        self.assertEqual(invoice.total, D("1100.00"))
        self.assertEqual(invoice.balance_due, D("0"))
        self.assertEqual(invoice.cost_total, D("440.00"))
        item = invoice.items.get(product_variant=self.bottle)
        self.assertEqual(
            (item.unit_price, item.unit_cost, item.cost_total), (D("100.00"), D("40.0000"), D("400.00"))
        )
        payment = CustomerPayment.objects.get()
        self.assertEqual((payment.amount, payment.allocated_amount), (D("1100.00"), D("1100.00")))
        self.assertEqual(payment.allocations.get().invoice, invoice)
        self.assertEqual(self.stock(self.bottle).quantity_on_hand, D("490"))
        self.assertEqual(customer_holding(self.walk_in, self.bottle.container_type), 10)

    def test_credit_invoice_creates_receivable_without_a_receipt(self):
        """AT-04."""
        invoice = self.sell(self.shop, [(self.bottle, "10")])

        self.assertEqual(invoice.balance_due, D("1000.00"))
        self.assertFalse(CustomerPayment.objects.exists())
        self.assertEqual(customer_balance(self.shop), D("1000.00"))
        self.assertEqual(invoice.due_date, TODAY)

    def test_cash_only_customer_cannot_take_credit(self):
        with self.assertRaisesMessage(SalesError, "Credit limit exceeded"):
            self.sell(self.walk_in, [(self.bottle, "10")], payment=cash("500"))
        self.assertFalse(SalesInvoice.objects.exists())
        self.assertEqual(self.stock(self.bottle).quantity_on_hand, D("500"))

    def test_credit_limit_counts_the_existing_balance(self):
        self.sell(self.shop, [(self.bottle, "45")])
        with self.assertRaisesMessage(SalesError, "Collect at least PKR 500.00"):
            self.sell(self.shop, [(self.bottle, "10")])
        self.sell(self.shop, [(self.bottle, "10")], payment=cash("500"))
        self.assertEqual(customer_balance(self.shop), D("5000.00"))

    def test_selling_more_than_stock_is_blocked(self):
        """AT-03."""
        with self.assertRaisesMessage(SalesError, "Not enough"):
            self.sell(self.walk_in, [(self.small, "101")], payment=cash("5050"))
        self.assertFalse(SalesInvoice.objects.exists())
        self.assertFalse(CustomerPayment.objects.exists())

    def test_amount_received_above_the_total_is_rejected(self):
        with self.assertRaisesMessage(SalesError, "more than the invoice total"):
            self.sell(self.walk_in, [(self.small, "1")], payment=cash("60"))
        self.assertFalse(SalesInvoice.objects.exists())

    def test_customer_specific_price_wins_and_is_copied(self):
        factories.price(self.bottle, "90.00", customer=self.shop)
        invoice = self.sell(self.shop, [(self.bottle, "3")])
        self.assertEqual(invoice.items.get().unit_price, D("90.00"))

    def test_missing_price_blocks_the_sale(self):
        other = factories.variant("AS-6L", D("6"))
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=self.main,
            lines=[StockLine(other, qty_in=D("5"), unit_cost=D("30"))],
            user=self.user,
            reason="opening",
        )
        with self.assertRaisesMessage(SalesError, "No retail price"):
            self.sell(self.shop, [(other, "1")])

    def test_every_size_sells_in_whole_units(self):
        """A bottle is not split, whether it comes back (19 L) or not (1.5 L)."""
        for variant in (self.bottle, self.small):
            with self.assertRaisesMessage(SalesError, "whole units"):
                self.sell(self.shop, [(variant, "1.5")])
        self.assertFalse(SalesInvoice.objects.exists())
        self.assertEqual(self.stock(self.small).quantity_on_hand, D("100"))

    def test_double_submission_posts_once(self):
        key = uuid.uuid4()
        first = self.sell(self.walk_in, [(self.small, "1")], payment=cash("50"), key=key)
        second = self.sell(self.walk_in, [(self.small, "1")], payment=cash("50"), key=key)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(CustomerPayment.objects.count(), 1)
        self.assertEqual(self.stock(self.small).quantity_on_hand, D("99"))

    def test_empties_returned_at_the_counter_reduce_the_holding(self):
        self.sell(self.walk_in, [(self.bottle, "5")], payment=cash("500"))
        self.sell(
            self.walk_in, [(self.bottle, "2")], payment=cash("200"), empties=[(self.bottle.container_type, 4)]
        )
        self.assertEqual(customer_holding(self.walk_in, self.bottle.container_type), 3)


class PaymentAllocationTests(SalesTestBase):
    def test_partial_payment_reduces_balance_and_keeps_the_rest_unapplied(self):
        """AT-05."""
        invoice = self.sell(self.shop, [(self.bottle, "10")])
        payment = record_payment(
            customer=self.shop,
            payment=PaymentInput(D("1500"), PaymentMethod.BANK_TRANSFER, "TRX-77"),
            payment_date=TODAY,
            user=self.user,
            allocations=[(invoice, D("600"))],
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.balance_due, D("400.00"))
        self.assertEqual(payment.unapplied_amount, D("900.00"))
        self.assertEqual(customer_balance(self.shop), D("-500.00"))

        later = self.sell(self.shop, [(self.bottle, "5")])
        allocate(payment, [(later, D("500")), (invoice, D("400"))], user=self.user)
        payment.refresh_from_db()
        self.assertEqual(payment.unapplied_amount, D("0"))
        self.assertEqual(customer_balance(self.shop), D("0"))

    def test_allocation_cannot_exceed_the_invoice_balance_or_the_payment(self):
        invoice = self.sell(self.shop, [(self.bottle, "10")])
        with self.assertRaisesMessage(PaymentError, "only PKR 1,000.00 outstanding"):
            record_payment(
                customer=self.shop,
                payment=cash("2000"),
                payment_date=TODAY,
                user=self.user,
                allocations=[(invoice, D("1200"))],
            )
        payment = record_payment(customer=self.shop, payment=cash("300"), payment_date=TODAY, user=self.user)
        with self.assertRaisesMessage(PaymentError, "Only PKR 300.00"):
            allocate(payment, [(invoice, D("400"))], user=self.user)

    def test_allocation_to_another_customers_invoice_is_rejected(self):
        other = self.sell(self.shop, [(self.bottle, "1")])
        payment = record_payment(
            customer=self.walk_in, payment=cash("100"), payment_date=TODAY, user=self.user
        )
        with self.assertRaisesMessage(PaymentError, "belongs to another customer"):
            allocate(payment, [(other, D("100"))], user=self.user)

    def test_non_cash_payment_needs_a_reference(self):
        with self.assertRaisesMessage(PaymentError, "transaction ID"):
            record_payment(
                customer=self.shop,
                payment=PaymentInput(D("100"), PaymentMethod.MOBILE_WALLET),
                payment_date=TODAY,
                user=self.user,
            )


class SalesReturnTests(SalesTestBase):
    def ret(self, invoice, quantity, condition=ReturnCondition.GOOD, warehouse=None, item=None):
        item = item or invoice.items.get(product_variant=self.bottle)
        return post_return(
            invoice,
            lines=[ReturnLine(item, D(quantity), condition, warehouse or self.main)],
            return_date=TODAY,
            reason="Leaking seal",
            user=self.user,
            submission_key=uuid.uuid4(),
        )

    def test_return_restocks_at_original_cost_and_credits_the_invoice(self):
        invoice = self.sell(self.shop, [(self.bottle, "10")])
        sales_return = self.ret(invoice, "4")

        invoice.refresh_from_db()
        self.assertEqual(sales_return.credit_amount, D("400.00"))
        self.assertEqual(sales_return.unapplied_amount, D("0"))
        self.assertEqual(invoice.balance_due, D("600.00"))
        balance = self.stock(self.bottle)
        self.assertEqual((balance.quantity_on_hand, balance.total_value), (D("494"), D("19760.00")))
        self.assertEqual(customer_holding(self.shop, self.bottle.container_type), 6)

    def test_return_on_a_paid_invoice_leaves_customer_credit(self):
        invoice = self.sell(self.walk_in, [(self.bottle, "3")], payment=cash("300"))
        sales_return = self.ret(invoice, "1")
        self.assertEqual(sales_return.unapplied_amount, D("100.00"))
        self.assertEqual(customer_balance(self.walk_in), D("-100.00"))

    def test_left_over_credit_pays_the_oldest_unpaid_bill(self):
        paid = self.sell(self.shop, [(self.bottle, "10")], payment=cash("1000"))
        owing = self.sell(self.shop, [(self.bottle, "3")])
        sales_return = self.ret(paid, "1", item=paid.items.get())
        owing.refresh_from_db()
        self.assertEqual(owing.balance_due, D("200.00"))
        self.assertEqual(sales_return.unapplied_amount, D("0"))

    def test_damaged_returns_go_to_the_damaged_location(self):
        invoice = self.sell(self.shop, [(self.bottle, "2")])
        with self.assertRaisesMessage(SalesError, "damaged-stock location"):
            self.ret(invoice, "1", ReturnCondition.DAMAGED, self.main)
        self.ret(invoice, "1", ReturnCondition.DAMAGED, self.damaged)
        self.assertEqual(self.stock(self.bottle, self.damaged).quantity_on_hand, D("1"))

    def test_cannot_return_more_than_was_invoiced(self):
        invoice = self.sell(self.shop, [(self.bottle, "3")])
        self.ret(invoice, "2")
        with self.assertRaisesMessage(SalesError, "more than the 1"):
            self.ret(invoice, "2")

    def test_good_and_damaged_lines_of_one_return_share_the_eligible_quantity(self):
        invoice = self.sell(self.shop, [(self.bottle, "3")])
        item = invoice.items.get()
        lines = [
            ReturnLine(item, D("2"), ReturnCondition.GOOD, self.main),
            ReturnLine(item, D("2"), ReturnCondition.DAMAGED, self.damaged),
        ]
        with self.assertRaisesMessage(SalesError, "more than the 1"):
            post_return(
                invoice,
                lines=lines,
                return_date=TODAY,
                reason="Mixed",
                user=self.user,
                submission_key=uuid.uuid4(),
            )
        lines[1] = ReturnLine(item, D("1"), ReturnCondition.DAMAGED, self.damaged)
        sales_return = post_return(
            invoice,
            lines=lines,
            return_date=TODAY,
            reason="Mixed",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(sales_return.credit_amount, item.line_total)

    def test_credits_of_partial_returns_add_up_to_the_line_total(self):
        factories.price(self.small, "33.33", customer=self.shop)
        invoice = self.sell(self.shop, [(self.small, "3")])
        item = invoice.items.get()
        credits = [self.ret(invoice, qty, item=item).credit_amount for qty in ("1", "2")]
        self.assertEqual(credits, [D("33.33"), D("66.66")])
        self.assertEqual(sum(credits), item.line_total)

    def test_every_size_comes_back_in_whole_units(self):
        invoice = self.sell(self.shop, [(self.small, "4")])
        with self.assertRaisesMessage(SalesError, "whole units"):
            self.ret(invoice, "1.5", item=invoice.items.get())


class SalesOrderTests(SalesTestBase):
    def make_order(self, quantity="20"):
        order = SalesOrder(customer=self.shop, order_date=TODAY, created_by=self.user)
        with transaction.atomic():
            assign_order_number(order)
            order.save()
        SalesOrderItem.objects.create(order=order, product_variant=self.bottle, quantity=D(quantity))
        price_order_items(order)
        return order

    def test_confirm_prices_the_order_and_it_stays_editable_until_planned(self):
        order = self.make_order()
        self.assertEqual(order.total, D("2000.00"))
        confirm_order(order, user=self.user)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.CONFIRMED)
        self.assertTrue(order.is_editable)
        with self.assertRaises(SalesError):
            confirm_order(order, user=self.user)

    def test_cancel_needs_a_reason(self):
        order = self.make_order()
        with self.assertRaisesMessage(SalesError, "reason"):
            cancel_order(order, user=self.user, reason=" ")
        cancel_order(order, user=self.user, reason="Customer changed mind")
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.CANCELLED)

    def test_order_dates_use_the_price_in_effect(self):
        order = self.make_order()
        order.order_date = date(2025, 12, 31)
        order.save()
        with self.assertRaisesMessage(SalesError, "No retail price"):
            price_order_items(order)
