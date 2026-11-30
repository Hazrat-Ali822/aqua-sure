"""Purchase-to-stock integration (SRS workflow 6.1, AT-01; Sprint 3 exit condition)."""

import uuid
from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem, PurchaseStatus
from apps.purchases.services import (
    PurchaseError,
    ReceiptLine,
    approve_purchase,
    assign_purchase_number,
    cancel_purchase,
    receive_goods,
)

D = Decimal


class PurchaseToStockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.label = factories.material("LBL", "Label 19 L")
        cls.supplier = factories.supplier()

    def make_purchase(self):
        purchase = PurchaseOrder(
            supplier=self.supplier, warehouse=self.main, order_date=date(2026, 11, 1), created_by=self.user
        )
        assign_purchase_number(purchase)
        purchase.save()
        self.cap_line = PurchaseOrderItem(
            purchase=purchase,
            raw_material=self.cap,
            ordered_qty=D("1000"),
            unit_price=D("2.50"),
            discount=D("100.00"),
            tax=D("50.00"),
        )
        self.label_line = PurchaseOrderItem(
            purchase=purchase, raw_material=self.label, ordered_qty=D("500"), unit_price=D("4.00")
        )
        for item in (self.cap_line, self.label_line):
            item.calculate()
            item.save()
        purchase.recalculate_totals()
        purchase.save()
        return purchase

    def receive(self, purchase, cap=("0", "0"), label=("0", "0"), key=None):
        return receive_goods(
            purchase,
            lines=[
                ReceiptLine(self.cap_line, D(cap[0]), D(cap[1])),
                ReceiptLine(self.label_line, D(label[0]), D(label[1])),
            ],
            warehouse=self.main,
            received_date=date(2026, 11, 5),
            user=self.user,
            submission_key=key or uuid.uuid4(),
        )

    def stock(self, material):
        balance = StockBalance.objects.filter(warehouse=self.main, raw_material=material).first()
        return balance.quantity_on_hand if balance else D("0")

    def test_totals_are_calculated_on_the_server(self):
        purchase = self.make_purchase()
        self.assertEqual(purchase.purchase_number, "PO-000001")
        self.assertEqual(self.cap_line.line_total, D("2450.00"))  # 2500 - 100 + 50
        self.assertEqual(purchase.subtotal, D("4500.00"))
        self.assertEqual(purchase.discount_total, D("100.00"))
        self.assertEqual(purchase.tax_total, D("50.00"))
        self.assertEqual(purchase.total, D("4450.00"))

    def test_draft_purchase_cannot_be_received(self):
        purchase = self.make_purchase()
        with self.assertRaisesMessage(PurchaseError, "only on approved orders"):
            self.receive(purchase, cap=("10", "0"))

    def test_partial_receipt_puts_only_accepted_quantity_into_stock(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        receipt = self.receive(purchase, cap=("600", "40"), label=("0", "0"))

        self.assertEqual(receipt.receipt_number, "GRN-000001")
        self.assertEqual(receipt.purchase, purchase)
        self.assertEqual(self.stock(self.cap), D("600"))
        self.assertEqual(self.stock(self.label), D("0"))
        item = receipt.items.get()
        self.assertEqual(
            (item.received_qty, item.accepted_qty, item.rejected_qty), (D("640"), D("600"), D("40"))
        )
        # Net cost excludes tax and spreads the discount: (2500 - 100) / 1000.
        self.assertEqual(item.unit_cost, D("2.4000"))
        movement = receipt.stock_movement
        self.assertEqual(movement.movement_type, MovementType.PURCHASE_RECEIPT)
        self.assertEqual(movement.source_number, "GRN-000001")
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.PARTIALLY_RECEIVED)

    def test_order_closes_when_everything_is_accepted(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        self.receive(purchase, cap=("600", "0"))
        self.receive(purchase, cap=("400", "0"), label=("500", "0"))
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.RECEIVED)
        self.assertEqual(self.stock(self.cap), D("1000"))
        with self.assertRaisesMessage(PurchaseError, "only on approved orders"):
            self.receive(purchase, cap=("1", "0"))

    def test_rejected_goods_do_not_reduce_the_outstanding_quantity(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        self.receive(purchase, cap=("0", "100"))
        self.cap_line.refresh_from_db()
        self.assertEqual(self.cap_line.outstanding_qty, D("1000"))
        self.assertEqual(self.stock(self.cap), D("0"))
        self.assertFalse(StockMovement.objects.exists())

    def test_over_receipt_is_blocked_and_nothing_is_saved(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        self.receive(purchase, cap=("900", "0"))
        with self.assertRaisesMessage(PurchaseError, "more than the 100.000 still on order"):
            self.receive(purchase, cap=("101", "0"), label=("10", "0"))
        self.assertEqual(self.stock(self.label), D("0"))
        self.assertEqual(purchase.receipts.count(), 1)

    def test_empty_receipt_is_rejected(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        with self.assertRaisesMessage(PurchaseError, "at least one item"):
            self.receive(purchase)

    def test_double_submission_posts_once(self):
        purchase = approve_purchase(self.make_purchase(), user=self.user)
        key = uuid.uuid4()
        first = self.receive(purchase, cap=("100", "0"), key=key)
        second = self.receive(purchase, cap=("100", "0"), key=key)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.stock(self.cap), D("100"))

    def test_approval_and_cancellation_rules(self):
        purchase = self.make_purchase()
        approve_purchase(purchase, user=self.user)
        with self.assertRaises(PurchaseError):
            approve_purchase(purchase, user=self.user)
        self.receive(purchase, cap=("1", "0"))
        with self.assertRaises(PurchaseError):
            cancel_purchase(purchase, user=self.user, reason="Supplier closed")

    def test_cancel_needs_a_reason(self):
        purchase = self.make_purchase()
        with self.assertRaisesMessage(PurchaseError, "reason"):
            cancel_purchase(purchase, user=self.user, reason=" ")
        cancel_purchase(purchase, user=self.user, reason="Ordered by mistake")
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.CANCELLED)
