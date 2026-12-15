"""The 1 L and 1.5 L sizes: plan, make, stock, sell, return, all on the same ledgers as the 19 L bottle."""

import uuid
from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.containers.models import CustomerContainerBalance
from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, WarehouseType
from apps.inventory.services import StockError, StockLine, post_adjustment, post_movement
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput
from apps.production.capacity import production_capacity
from apps.production.forms import BatchForm
from apps.production.models import BatchStatus, Recipe, RecipeItem
from apps.production.services import (
    ProductionError,
    approve_recipe,
    assign_recipe_version,
    complete_batch,
    plan_batch,
)
from apps.sales.forms import SaleLineForm, SalesOrderItemForm
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, SalesError, post_counter_sale, post_return

D = Decimal
DAY = date(2026, 12, 14)


class SmallSizeChainTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.litre = factories.variant("AQ-1L", D("1"))
        cls.litre_half = factories.variant("AQ-1500", D("1.5"))
        cls.pet1 = factories.material("PET-1L", "1 L empty bottle")
        cls.pet15 = factories.material("PET-15L", "1.5 L empty bottle")
        cls.cap = factories.material("CAP-28", "28 mm cap")  # one cap fits both sizes
        cls.walk_in = factories.customer(
            "WALK-IN", "Walk-in customer", customer_type="Walk-in (unregistered)"
        )
        factories.price(cls.litre, "60.00")
        factories.price(cls.litre_half, "90.00")
        post_adjustment(
            warehouse=cls.main,
            lines=[
                StockLine(cls.pet1, qty_in=D("1000"), unit_cost=D("9")),
                StockLine(cls.pet15, qty_in=D("600"), unit_cost=D("12")),
                StockLine(cls.cap, qty_in=D("1300"), unit_cost=D("1.5")),
            ],
            user=cls.user,
            movement_date=DAY,
            reason="opening",
        )
        for variant, bottle in ((cls.litre, cls.pet1), (cls.litre_half, cls.pet15)):
            recipe = Recipe(
                product_variant=variant,
                recipe_code=f"std-{variant.sku.lower()}",
                output_qty=D("100"),
                effective_from=date(2026, 1, 1),
            )
            assign_recipe_version(recipe)
            recipe.save()
            RecipeItem.objects.create(recipe=recipe, raw_material=bottle, quantity_required=D("100"))
            RecipeItem.objects.create(recipe=recipe, raw_material=cls.cap, quantity_required=D("100"))
            approve_recipe(recipe, user=cls.user)

    def stock(self, item):
        field = "product_variant" if hasattr(item, "sku") else "raw_material"
        balance = StockBalance.objects.filter(warehouse=self.main, **{field: item}).first()
        return balance.quantity_on_hand if balance else D("0")

    def capacity(self):
        return {line.variant: line for line in production_capacity(self.main, DAY)}

    def plan(self, variant, qty):
        return plan_batch(
            product_variant=variant,
            warehouse=self.main,
            production_date=DAY,
            planned_qty=D(qty),
            user=self.user,
        )

    def make(self, batch, made, good, bad, bottle, bottle_used, cap_used):
        return complete_batch(
            batch,
            actual_qty=D(made),
            accepted_qty=D(good),
            rejected_qty=D(bad),
            consumption={bottle.pk: D(bottle_used), self.cap.pk: D(cap_used)},
            checks=[],
            user=self.user,
            completion_key=uuid.uuid4(),
        )

    def test_capacity_counts_the_shared_cap_once(self):
        lines = self.capacity()
        self.assertEqual((lines[self.litre].can_make, lines[self.litre].limited_by), (1000, self.pet1))
        self.assertEqual(
            (lines[self.litre_half].can_make, lines[self.litre_half].limited_by), (600, self.pet15)
        )

        self.plan(self.litre, "800")  # takes 800 of the 1300 caps

        lines = self.capacity()
        self.assertEqual((lines[self.litre].can_make, lines[self.litre].limited_by), (200, self.pet1))
        self.assertEqual(
            (lines[self.litre_half].can_make, lines[self.litre_half].limited_by), (500, self.cap)
        )

    def test_made_bottles_become_stock_and_sell_like_any_other_size(self):
        litre_batch = self.plan(self.litre, "500")
        half_batch = self.plan(self.litre_half, "400")
        self.make(litre_batch, "500", "490", "10", self.pet1, "500", "500")
        self.make(half_batch, "400", "400", "0", self.pet15, "400", "400")

        # Materials went out and only the good bottles came in.
        self.assertEqual(
            (self.stock(self.pet1), self.stock(self.pet15), self.stock(self.cap)),
            (D("500"), D("200"), D("400")),
        )
        self.assertEqual((self.stock(self.litre), self.stock(self.litre_half)), (D("490"), D("400")))
        litre_batch.refresh_from_db()
        self.assertEqual(litre_batch.status, BatchStatus.COMPLETED)
        # 500 x (9 + 1.5) over 490 good bottles.
        self.assertEqual(litre_batch.unit_cost, D("10.7143"))

        invoice = post_counter_sale(
            customer=self.walk_in,
            warehouse=self.main,
            lines=[InvoiceLine(self.litre, D("10")), InvoiceLine(self.litre_half, D("4"))],
            invoice_date=DAY,
            user=self.user,
            payment=PaymentInput(D("960"), PaymentMethod.CASH),
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(invoice.total, D("960.00"))
        self.assertEqual((self.stock(self.litre), self.stock(self.litre_half)), (D("480"), D("396")))
        self.assertFalse(CustomerContainerBalance.objects.exists())  # one-way bottles leave no container

        post_return(
            invoice,
            lines=[
                ReturnLine(
                    invoice.items.get(product_variant=self.litre), D("2"), ReturnCondition.GOOD, self.main
                )
            ],
            return_date=DAY,
            reason="Wrong size",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(self.stock(self.litre), D("482"))

        out = StringIO()
        call_command("check_ledger", stdout=out)
        self.assertIn("All accounts reconcile.", out.getvalue())

    def test_bottles_are_planned_made_and_sold_in_whole_numbers(self):
        with self.assertRaisesMessage(ProductionError, "whole number"):
            self.plan(self.litre, "10.5")
        batch = self.plan(self.litre, "10")
        with self.assertRaisesMessage(ProductionError, "whole numbers"):
            self.make(batch, "9.5", "9.5", "0", self.pet1, "10", "10")
        with self.assertRaisesMessage(SalesError, "whole units"):
            post_counter_sale(
                customer=self.walk_in,
                warehouse=self.main,
                lines=[InvoiceLine(self.litre, D("2.5"))],
                invoice_date=DAY,
                user=self.user,
                payment=None,
                submission_key=uuid.uuid4(),
            )

    def test_stock_cannot_hold_part_of_a_bottle_but_materials_can(self):
        kilo = factories.unit("kg", "Kilogram", decimal_places=2)
        mineral = factories.material("MIN", "Mineral mix")
        mineral.unit = kilo
        mineral.save()
        with self.assertRaisesMessage(StockError, "whole units"):
            post_movement(
                movement_type=MovementType.ADJUSTMENT,
                warehouse=self.main,
                lines=[StockLine(self.litre, qty_in=D("2.5"), unit_cost=D("5"))],
                user=self.user,
                reason="count",
            )
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=self.main,
            lines=[StockLine(mineral, qty_in=D("2.5"), unit_cost=D("5"))],
            user=self.user,
            reason="count",
        )
        self.assertEqual(self.stock(mineral), D("2.5"))

    def test_forms_ask_for_whole_bottles(self):
        batch_form = BatchForm(
            {
                "product_variant": self.litre.pk,
                "warehouse": self.main.pk,
                "production_date": DAY.isoformat(),
                "planned_qty": "10.5",
            }
        )
        self.assertFalse(batch_form.is_valid())
        self.assertEqual(batch_form.errors["planned_qty"], ["Enter a whole number, without decimals."])

        sale_line = SaleLineForm({"product_variant": self.litre.pk, "quantity": "2.5"})
        self.assertFalse(sale_line.is_valid())
        self.assertIn("quantity", sale_line.errors)

        order_line = SalesOrderItemForm({"product_variant": self.litre_half.pk, "quantity": "2.5"})
        self.assertFalse(order_line.is_valid())
        self.assertIn("whole number", order_line.errors["quantity"][0])
        order_line = SalesOrderItemForm({"product_variant": self.litre_half.pk, "quantity": "3"})
        self.assertTrue(order_line.is_valid(), order_line.errors)
