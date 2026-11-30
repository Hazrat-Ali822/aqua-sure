import threading
import unittest
from decimal import Decimal

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from apps.core.immutable import ImmutableRecordError
from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, StockMovement, StockMovementLine
from apps.inventory.services import (
    InsufficientStock,
    StockError,
    StockLine,
    available_quantity,
    post_movement,
    reverse_movement,
)

D = Decimal


class LedgerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.cap = factories.material()

    def receive(self, qty, cost, movement_type=MovementType.ADJUSTMENT):
        return post_movement(
            movement_type=movement_type,
            warehouse=self.main,
            user=self.user,
            lines=[StockLine(item=self.cap, qty_in=D(qty), unit_cost=D(cost))],
        )

    def issue(self, qty):
        return post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=self.main,
            user=self.user,
            lines=[StockLine(item=self.cap, qty_out=D(qty))],
        )

    def balance(self):
        return StockBalance.objects.get(warehouse=self.main, raw_material=self.cap)

    def test_weighted_average_cost(self):
        self.receive("100", "2.00")
        self.receive("50", "3.50")
        balance = self.balance()
        self.assertEqual(balance.quantity_on_hand, D("150"))
        self.assertEqual(balance.average_cost, D("2.5000"))  # (200 + 175) / 150
        movement = self.issue("30")
        line = movement.lines.get()
        self.assertEqual(line.unit_cost, D("2.5000"))
        self.assertEqual(line.total_cost, D("75.00"))
        self.assertEqual(line.quantity_after, D("120"))
        self.assertEqual(self.balance().value, D("300.00"))

    def test_value_reconciles_to_ledger_to_the_paisa(self):
        # Three units for PKR 10 give an average of 3.3333; rounding must not leave value behind.
        self.receive("3", "3.3333")
        balance = self.balance()
        self.assertEqual(balance.total_value, D("10.00"))
        self.issue("1")
        self.issue("1")
        self.assertEqual(self.balance().total_value, D("3.33"))
        self.issue("1")
        balance = self.balance()
        self.assertEqual((balance.quantity_on_hand, balance.total_value), (D("0"), D("0")))
        posted_in = sum(line.total_cost for line in StockMovementLine.objects.filter(qty_in__gt=0))
        posted_out = sum(line.total_cost for line in StockMovementLine.objects.filter(qty_out__gt=0))
        self.assertEqual(posted_in, posted_out)

    def test_exact_total_cost_is_kept(self):
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=self.main,
            user=self.user,
            lines=[StockLine(item=self.cap, qty_in=D("195"), total_cost=D("706.00"))],
        )
        balance = self.balance()
        self.assertEqual(balance.total_value, D("706.00"))
        self.assertEqual(balance.average_cost, D("3.6205"))

    def test_movement_numbers_are_sequential(self):
        first, second = self.receive("1", "1"), self.receive("1", "1")
        self.assertEqual(first.movement_number, "SM-000001")
        self.assertEqual(second.movement_number, "SM-000002")

    def test_issue_beyond_stock_is_blocked_and_nothing_is_saved(self):
        self.receive("10", "2")
        with self.assertRaises(InsufficientStock) as raised:
            self.issue("11")
        self.assertEqual(raised.exception.available, D("10"))
        self.assertEqual(self.balance().quantity_on_hand, D("10"))
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_failed_posting_does_not_consume_a_document_number(self):
        self.receive("1", "1")
        with self.assertRaises(InsufficientStock):
            self.issue("5")
        self.assertEqual(self.receive("1", "1").movement_number, "SM-000002")

    def test_invalid_lines_are_rejected(self):
        bad_lines = (
            [],
            [StockLine(item=self.cap, qty_in=D("1"), qty_out=D("1"), unit_cost=D("1"))],
            [StockLine(item=self.cap, qty_in=D("1"))],
            [StockLine(item=self.cap, qty_out=D("-1"))],
            [StockLine(item=self.main, qty_in=D("1"), unit_cost=D("1"))],
        )
        for lines in bad_lines:
            with self.subTest(lines=lines), self.assertRaises(StockError):
                post_movement(
                    movement_type=MovementType.ADJUSTMENT, warehouse=self.main, user=self.user, lines=lines
                )

    def test_inactive_warehouse_is_rejected(self):
        closed = factories.warehouse(code="OLD", name="Closed", active=False)
        with self.assertRaises(StockError):
            post_movement(
                movement_type=MovementType.ADJUSTMENT,
                warehouse=closed,
                user=self.user,
                lines=[StockLine(item=self.cap, qty_in=D("1"), unit_cost=D("1"))],
            )

    def test_posted_movements_cannot_be_edited_or_deleted(self):
        movement = self.receive("5", "1")
        line = movement.lines.get()
        movement.notes = "changed"
        for action in (movement.save, movement.delete, line.save, line.delete):
            with self.subTest(action=action), self.assertRaises(ImmutableRecordError):
                action()
        with self.assertRaises(ImmutableRecordError):
            StockMovementLine.objects.update(qty_in=D("500"))

    def test_database_rejects_negative_balance(self):
        self.receive("5", "1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockBalance.objects.filter(pk=self.balance().pk).update(quantity_on_hand=D("-1"))

    def test_reversal_restores_stock_and_cannot_repeat(self):
        movement = self.receive("40", "2")
        reversal = reverse_movement(movement, user=self.user, notes="Entered twice")
        self.assertEqual(reversal.movement_type, MovementType.REVERSAL)
        self.assertEqual(reversal.reverses, movement)
        self.assertEqual(available_quantity(self.main, self.cap), D("0"))
        with self.assertRaisesMessage(StockError, "already been reversed"):
            reverse_movement(movement, user=self.user, notes="again")

    def test_reversal_needs_stock_still_on_hand(self):
        movement = self.receive("10", "2")
        self.issue("8")
        with self.assertRaises(InsufficientStock):
            reverse_movement(movement, user=self.user, notes="Wrong entry")

    def test_only_adjustments_are_reversible_here(self):
        movement = self.receive("10", "2", movement_type=MovementType.PURCHASE_RECEIPT)
        with self.assertRaisesMessage(StockError, "cannot be reversed here"):
            reverse_movement(movement, user=self.user, notes="No")

    @unittest.skipUnless(connection.vendor == "postgresql", "trigger exists on PostgreSQL only")
    def test_database_trigger_blocks_raw_ledger_edits(self):
        self.receive("5", "1")
        for sql in (
            "UPDATE inventory_stockmovementline SET qty_in = 500",
            "DELETE FROM inventory_stockmovement",
        ):
            with (
                self.subTest(sql=sql),
                self.assertRaises(DatabaseError),
                transaction.atomic(),
                connection.cursor() as cursor,
            ):
                cursor.execute(sql)


@unittest.skipUnless(connection.vendor == "postgresql", "row locking needs PostgreSQL (SRS AT-12)")
class ConcurrentIssueTests(TransactionTestCase):
    """Two people issue the last units at the same moment: exactly one succeeds."""

    def test_last_units_cannot_be_issued_twice(self):
        user, main, cap = factories.user(), factories.warehouse(), factories.material()
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=main,
            user=user,
            lines=[StockLine(item=cap, qty_in=D("10"), unit_cost=D("1"))],
        )
        results, barrier = [], threading.Barrier(2)

        def issue():
            barrier.wait()
            try:
                post_movement(
                    movement_type=MovementType.ADJUSTMENT,
                    warehouse=main,
                    user=user,
                    lines=[StockLine(item=cap, qty_out=D("10"))],
                )
                results.append("ok")
            except InsufficientStock:
                results.append("blocked")
            finally:
                connection.close()

        threads = [threading.Thread(target=issue) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["blocked", "ok"])
        self.assertEqual(available_quantity(main, cap), D("0"))
