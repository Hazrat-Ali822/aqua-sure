"""Production-to-stock integration (SRS workflow 6.2, AT-02; Sprint 3 exit condition)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.inventory.services import StockLine, post_movement
from apps.production.models import (
    BatchStatus,
    CheckResult,
    QualityParameter,
    Recipe,
    RecipeItem,
    RecipeStatus,
)
from apps.production.services import (
    CheckEntry,
    ProductionError,
    approve_recipe,
    assign_recipe_version,
    cancel_batch,
    complete_batch,
    effective_recipe,
    new_recipe_version,
    plan_batch,
)

D = Decimal
DAY = date(2026, 11, 10)


class ProductionFixtures:
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.label = factories.material("LBL", "Label 19 L")
        cls.bottle = factories.variant()
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            user=cls.user,
            lines=[
                StockLine(item=cls.cap, qty_in=D("1000"), unit_cost=D("2.00")),
                StockLine(item=cls.label, qty_in=D("1000"), unit_cost=D("1.50")),
            ],
        )

    def make_recipe(self, start=date(2026, 1, 1), approve=True):
        recipe = Recipe(
            product_variant=self.bottle, recipe_code="std-19l", output_qty=D("100"), effective_from=start
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        RecipeItem.objects.create(
            recipe=recipe, raw_material=self.label, quantity_required=D("100"), wastage_percent=D("2")
        )
        return approve_recipe(recipe, user=self.user) if approve else recipe


class RecipeTests(ProductionFixtures, TestCase):
    def test_versions_and_supersession(self):
        first = self.make_recipe()
        self.assertEqual((first.recipe_code, first.version), ("STD-19L", 1))
        second = new_recipe_version(first, user=self.user)
        self.assertEqual(second.version, 2)
        self.assertEqual(second.items.count(), 2)
        second.effective_from = date(2026, 12, 1)
        second.save()
        approve_recipe(second, user=self.user)
        first.refresh_from_db()
        self.assertEqual(first.effective_to, date(2026, 11, 30))
        self.assertEqual(effective_recipe(self.bottle, date(2026, 11, 30)), first)
        self.assertEqual(effective_recipe(self.bottle, date(2026, 12, 1)), second)

    def test_recipe_cannot_start_before_an_approved_one(self):
        self.make_recipe(start=date(2026, 6, 1))
        earlier = self.make_recipe(start=date(2026, 1, 1), approve=False)
        with self.assertRaisesMessage(ProductionError, "Choose a later start date"):
            approve_recipe(earlier, user=self.user)

    def test_recipe_needs_materials(self):
        recipe = Recipe(
            product_variant=self.bottle, recipe_code="EMPTY", output_qty=D("1"), effective_from=DAY
        )
        assign_recipe_version(recipe)
        recipe.save()
        with self.assertRaisesMessage(ProductionError, "at least one material"):
            approve_recipe(recipe, user=self.user)
        self.assertEqual(Recipe.objects.get(pk=recipe.pk).status, RecipeStatus.DRAFT)


class ProductionToStockTests(ProductionFixtures, TestCase):
    def setUp(self):
        self.recipe = self.make_recipe()
        self.ph = QualityParameter.objects.create(
            code="PH", name="pH", min_value=D("6.5"), max_value=D("8.5")
        )
        self.tds = QualityParameter.objects.create(code="TDS", name="TDS", unit="mg/L")

    def stock(self, item):
        field = "raw_material" if item in (self.cap, self.label) else "product_variant"
        balance = StockBalance.objects.filter(warehouse=self.main, **{field: item}).first()
        return balance.quantity_on_hand if balance else D("0")

    def plan(self, qty="200"):
        return plan_batch(
            product_variant=self.bottle,
            warehouse=self.main,
            production_date=DAY,
            planned_qty=D(qty),
            user=self.user,
        )

    def complete(self, batch, actual="200", accepted="195", rejected="5", cap="200", label="204", key=None):
        return complete_batch(
            batch,
            actual_qty=D(actual),
            accepted_qty=D(accepted),
            rejected_qty=D(rejected),
            consumption={self.cap.pk: D(cap), self.label.pk: D(label)},
            checks=[CheckEntry(self.ph, D("7.2")), CheckEntry(self.tds, D("120"))],
            user=self.user,
            completion_key=key or uuid.uuid4(),
        )

    def test_planning_uses_the_effective_recipe_and_wastage(self):
        batch = self.plan()
        self.assertEqual(batch.batch_number, "PB-000001")
        self.assertEqual(batch.recipe, self.recipe)
        planned = {row.raw_material_id: row.planned_qty for row in batch.consumptions.all()}
        self.assertEqual(planned, {self.cap.pk: D("200.000"), self.label.pk: D("204.000")})

    def test_no_recipe_in_effect_blocks_planning(self):
        with self.assertRaisesMessage(ProductionError, "No approved recipe"):
            plan_batch(
                product_variant=self.bottle,
                warehouse=self.main,
                production_date=date(2025, 12, 31),
                planned_qty=D("10"),
                user=self.user,
            )

    def test_completion_posts_consumption_and_only_accepted_output(self):
        batch = self.complete(self.plan())

        self.assertEqual(batch.status, BatchStatus.COMPLETED)
        self.assertEqual(self.stock(self.cap), D("800"))
        self.assertEqual(self.stock(self.label), D("796"))
        self.assertEqual(self.stock(self.bottle), D("195"))  # rejected 5 never enter stock
        # Material cost: 200 x 2.00 + 204 x 1.50 = 706.00, carried by 195 accepted units.
        self.assertEqual(batch.material_cost, D("706.00"))
        self.assertEqual(batch.unit_cost, D("3.6205"))
        output = StockMovement.objects.get(movement_type=MovementType.PRODUCTION_OUTPUT)
        self.assertEqual(output.source_number, batch.batch_number)
        self.assertEqual(output.lines.get().qty_in, D("195"))
        results = {check.parameter_name: check.result for check in batch.quality_checks.all()}
        self.assertEqual(results, {"pH": CheckResult.PASS, "TDS": CheckResult.RECORDED})

    def test_failed_quality_check_is_recorded(self):
        batch = plan_batch(
            product_variant=self.bottle,
            warehouse=self.main,
            production_date=DAY,
            planned_qty=D("10"),
            user=self.user,
        )
        batch = complete_batch(
            batch,
            actual_qty=D("10"),
            accepted_qty=D("0"),
            rejected_qty=D("10"),
            consumption={self.cap.pk: D("10")},
            checks=[CheckEntry(self.ph, D("9.1"), "Too alkaline")],
            user=self.user,
            completion_key=uuid.uuid4(),
        )
        self.assertTrue(batch.has_failed_checks)
        self.assertEqual(self.stock(self.bottle), D("0"))
        self.assertIsNone(batch.unit_cost)

    def test_output_must_reconcile(self):
        batch = self.plan()
        with self.assertRaisesMessage(ProductionError, "must equal the actual output"):
            self.complete(batch, actual="200", accepted="190", rejected="5")
        self.assertEqual(self.stock(self.cap), D("1000"))

    def test_material_shortage_blocks_completion_and_saves_nothing(self):
        batch = self.plan()
        with self.assertRaisesMessage(ProductionError, "Not enough"):
            self.complete(batch, cap="1500")
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)
        self.assertEqual(self.stock(self.label), D("1000"))
        self.assertFalse(
            StockMovement.objects.filter(movement_type=MovementType.PRODUCTION_CONSUMPTION).exists()
        )

    def test_double_completion_posts_once(self):
        batch = self.plan()
        key = uuid.uuid4()
        self.complete(batch, key=key)
        self.complete(batch, key=key)
        self.assertEqual(self.stock(self.bottle), D("195"))
        with self.assertRaisesMessage(ProductionError, "Only planned batches"):
            self.complete(batch)

    def test_recipe_change_does_not_alter_planned_batch(self):
        batch = self.plan()
        newer = new_recipe_version(self.recipe, user=self.user)
        newer.effective_from = DAY - timedelta(days=1)
        newer.save()
        approve_recipe(newer, user=self.user)
        batch.refresh_from_db()
        self.assertEqual(batch.recipe, self.recipe)

    def test_cancel_planned_batch(self):
        batch = cancel_batch(self.plan(), user=self.user, reason="Machine down")
        self.assertEqual(batch.status, BatchStatus.CANCELLED)
        with self.assertRaises(ProductionError):
            self.complete(batch)
