"""Stock transfers between locations (FR-029, ERD section 8)."""

from decimal import Decimal

from django.test import TestCase

from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.inventory.services import (
    InsufficientStock,
    StockError,
    StockLine,
    TransferLine,
    post_movement,
    transfer_stock,
)

D = Decimal


class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.van = factories.vehicle_location()
        cls.bottle = factories.variant()
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("3"), unit_cost=D("10.0000"))],
            user=cls.user,
        )
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("3"), total_cost=D("31.00"))],
            user=cls.user,
        )

    def balance(self, warehouse):
        return StockBalance.objects.get(warehouse=warehouse, product_variant=self.bottle)

    def test_transfer_moves_quantity_and_value_without_changing_the_total(self):
        movement_out, movement_in = transfer_stock(
            from_warehouse=self.main,
            to_warehouse=self.van,
            lines=[TransferLine(self.bottle, D("4"))],
            user=self.user,
        )
        self.assertEqual(
            (movement_out.movement_type, movement_in.movement_type),
            (MovementType.TRANSFER_OUT, MovementType.TRANSFER_IN),
        )
        main, van = self.balance(self.main), self.balance(self.van)
        self.assertEqual((main.quantity_on_hand, van.quantity_on_hand), (D("2"), D("4")))
        self.assertEqual(main.total_value + van.total_value, D("61.00"))
        self.assertEqual(movement_out.lines.get().total_cost, movement_in.lines.get().total_cost)

    def test_transfer_back_of_everything_restores_the_exact_value(self):
        transfer_stock(
            from_warehouse=self.main,
            to_warehouse=self.van,
            lines=[TransferLine(self.bottle, D("6"))],
            user=self.user,
        )
        transfer_stock(
            from_warehouse=self.van,
            to_warehouse=self.main,
            lines=[TransferLine(self.bottle, D("6"))],
            user=self.user,
        )
        self.assertEqual(self.balance(self.main).total_value, D("61.00"))
        self.assertEqual(self.balance(self.van).total_value, D("0"))

    def test_transfer_needs_stock_and_two_locations(self):
        with self.assertRaises(InsufficientStock):
            transfer_stock(
                from_warehouse=self.main,
                to_warehouse=self.van,
                lines=[TransferLine(self.bottle, D("7"))],
                user=self.user,
            )
        with self.assertRaises(StockError):
            transfer_stock(
                from_warehouse=self.main,
                to_warehouse=self.main,
                lines=[TransferLine(self.bottle, D("1"))],
                user=self.user,
            )
        self.assertFalse(StockMovement.objects.filter(movement_type=MovementType.TRANSFER_OUT).exists())
