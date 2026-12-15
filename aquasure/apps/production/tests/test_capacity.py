"""What can be made now: free material, wastage, godowns, and the plan form warning."""

from datetime import date
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.production.capacity import plain_number, production_capacity
from apps.production.models import ProductionBatch, Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, plan_batch

D = Decimal
TODAY = timezone.localdate()
LONG_AGO = date(2020, 1, 1)
WARNING = "Only 50 bottles can be made with the material in this godown (Cap 55 mm runs out first). "
WARNING += "Tick the box to plan anyway."


class CapacityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user("planner")
        cls.main = factories.warehouse(is_default=True)
        cls.other = factories.warehouse("OTH", "Other godown")
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.seal = factories.material("SEAL", "Seal")
        cls.variant = factories.variant("AS-19L")

    def add_recipe(self, variant=None, items=None, output="100"):
        recipe = Recipe(
            product_variant=variant or self.variant,
            recipe_code="std",
            output_qty=D(output),
            effective_from=LONG_AGO,
        )
        assign_recipe_version(recipe)
        recipe.save()
        for material, qty, wastage in items or [(self.cap, "100", "0")]:
            RecipeItem.objects.create(
                recipe=recipe, raw_material=material, quantity_required=D(qty), wastage_percent=D(wastage)
            )
        approve_recipe(recipe, user=self.user)
        return recipe

    def stock(self, material, qty, warehouse=None):
        post_adjustment(
            warehouse=warehouse or self.main,
            lines=[StockLine(material, qty_in=D(qty), unit_cost=D("2"))],
            user=self.user,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )

    def plan(self, qty, warehouse=None, variant=None):
        return plan_batch(
            product_variant=variant or self.variant,
            warehouse=warehouse or self.main,
            production_date=TODAY,
            planned_qty=D(qty),
            user=self.user,
        )

    def lines(self, warehouse=None):
        return {line.variant: line for line in production_capacity(warehouse or self.main, TODAY)}

    def test_no_stock_is_zero_limited_by_first_material(self):
        self.add_recipe(items=[(self.cap, "100", "0"), (self.seal, "100", "0")])
        line = self.lines()[self.variant]
        self.assertEqual(line.can_make, 0)
        self.assertEqual(line.limited_by, self.cap)

    def test_smallest_material_limits(self):
        self.add_recipe(items=[(self.cap, "100", "0"), (self.seal, "200", "0")])
        self.stock(self.cap, "500")
        self.stock(self.seal, "300")
        line = self.lines()[self.variant]
        self.assertEqual(line.can_make, 150)
        self.assertEqual(line.limited_by, self.seal)

    def test_wastage_is_applied(self):
        self.add_recipe(items=[(self.cap, "100", "10")])
        self.stock(self.cap, "110")
        self.assertEqual(self.lines()[self.variant].can_make, 100)
        self.stock(self.cap, "10")
        self.assertEqual(self.lines()[self.variant].can_make, 109)  # floor(120 / 1.1)

    def test_every_material_shows_its_free_quantity_need_and_bottles_with_the_limiting_one_first(self):
        self.add_recipe(items=[(self.cap, "100", "0"), (self.seal, "200", "10")])
        self.stock(self.cap, "500")
        self.stock(self.seal, "330")
        self.plan("50")  # 50 bottles planned: 50 caps and 110 seals are spoken for
        line = self.lines()[self.variant]
        self.assertEqual([m.material for m in line.materials], [self.seal, self.cap])
        seal, cap = line.materials
        self.assertEqual((seal.free, seal.per_bottle, seal.possible), (D("220"), D("2.2"), 100))
        self.assertEqual((cap.free, cap.per_bottle, cap.possible), (D("450"), D("1"), 450))
        self.assertEqual((line.can_make, line.limited_by), (100, self.seal))

    def test_numbers_are_shown_without_trailing_zeros(self):
        self.assertEqual(plain_number(D("1.0200000"), 4), "1.02")
        self.assertEqual(plain_number(D("396.000"), 3), "396")
        self.assertEqual(plain_number(D("1234.5"), 3), "1,234.5")
        self.assertEqual(plain_number(D("0"), 3), "0")
        self.assertEqual(plain_number(D("0.00004"), 4), "under 0.0001")

    def test_recipe_output_quantity_scales(self):
        self.add_recipe(items=[(self.cap, "50", "0")], output="10")  # 5 caps per bottle
        self.stock(self.cap, "104")
        self.assertEqual(self.lines()[self.variant].can_make, 20)

    def test_planned_batch_in_same_godown_reduces_free_material(self):
        self.add_recipe()
        self.stock(self.cap, "500")
        self.plan("200")
        self.assertEqual(self.lines()[self.variant].can_make, 300)

    def test_planned_batch_in_other_godown_does_not_reduce(self):
        self.add_recipe()
        self.stock(self.cap, "500")
        self.stock(self.cap, "500", self.other)
        self.plan("200", self.other)
        self.assertEqual(self.lines()[self.variant].can_make, 500)
        self.assertEqual(self.lines(self.other)[self.variant].can_make, 300)

    def test_over_planned_material_never_goes_below_zero(self):
        self.add_recipe()
        self.stock(self.cap, "100")
        self.plan("300")
        self.assertEqual(self.lines()[self.variant].can_make, 0)

    def test_cancelled_batch_does_not_reduce(self):
        from apps.production.services import cancel_batch

        self.add_recipe()
        self.stock(self.cap, "500")
        cancel_batch(self.plan("200"), user=self.user, reason="Not needed")
        self.assertEqual(self.lines()[self.variant].can_make, 500)

    def test_no_recipe_in_effect(self):
        line = self.lines()[self.variant]
        self.assertIsNone(line.can_make)
        self.assertIsNone(line.limited_by)

    def test_inactive_variant_is_left_out(self):
        self.variant.active = False
        self.variant.save(update_fields=["active"])
        self.assertEqual(production_capacity(self.main, TODAY), [])

    def test_query_count_is_fixed(self):
        self.add_recipe()
        self.stock(self.cap, "500")

        def count():
            with CaptureQueriesContext(connection) as queries:
                production_capacity(self.main, TODAY)
            return len(queries)

        one = count()
        for n in range(4):
            variant = factories.variant(f"SKU-{n}", D(30 + n))
            self.add_recipe(variant=variant, items=[(self.cap, "100", "0"), (self.seal, "10", "5")])
        self.assertEqual(len(production_capacity(self.main, TODAY)), 5)
        self.assertEqual(count(), one)


class PlanFormCapacityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.main = factories.warehouse(is_default=True)
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.variant = factories.variant("AS-19L")
        cls.supervisor = make_user("supervisor", roles.PRODUCTION_SUPERVISOR)
        owner = factories.user("approver")
        recipe = Recipe(
            product_variant=cls.variant, recipe_code="std", output_qty=D("100"), effective_from=LONG_AGO
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=cls.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=owner)
        post_adjustment(
            warehouse=cls.main,
            lines=[StockLine(cls.cap, qty_in=D("50"), unit_cost=D("2"))],
            user=owner,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )

    def post(self, qty, **extra):
        self.client.force_login(self.supervisor)
        data = {
            "product_variant": str(self.variant.pk),
            "warehouse": str(self.main.pk),
            "production_date": TODAY.isoformat(),
            "planned_qty": qty,
            "notes": "",
            **extra,
        }
        return self.client.post(reverse("production:batch_create"), data)

    def test_page_shows_the_table_and_note(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("production:batch_create"))
        self.assertContains(response, "What you can make now")
        self.assertContains(response, "Runs out first")
        self.assertContains(response, "Each line assumes all this material goes to that product.")
        self.assertContains(response, "Cap 55 mm")
        self.assertNotContains(response, "Plan anyway")

    def test_page_shows_the_figures_behind_runs_out_first(self):
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("production:batch_create"))
        self.assertContains(response, "50 pc free, 1 pc for each bottle")
        # One material only: there is no longer list to open.
        self.assertNotContains(response, "All materials for")

    def test_page_lists_every_material_when_the_recipe_has_more_than_one(self):
        seal = factories.material("SEAL", "Seal")
        variant = factories.variant("AS-5L", D("5"))
        recipe = Recipe(
            product_variant=variant, recipe_code="std", output_qty=D("10"), effective_from=LONG_AGO
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("10"))
        RecipeItem.objects.create(recipe=recipe, raw_material=seal, quantity_required=D("10"))
        approve_recipe(recipe, user=factories.user("second-approver"))
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("production:batch_create"))
        self.assertContains(response, "All materials for")
        self.assertContains(response, "Seal: 0 pc free ÷ 1 pc for each bottle = 0 bottles")
        self.assertContains(response, "Cap 55 mm: 50 pc free ÷ 1 pc for each bottle = 50 bottles")

    def test_page_lists_variant_without_recipe(self):
        factories.variant("AS-5L", D("5"))
        self.client.force_login(self.supervisor)
        self.assertContains(self.client.get(reverse("production:batch_create")), "No recipe yet")

    def test_more_than_can_make_warns_and_saves_nothing(self):
        response = self.post("51")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, WARNING, html=False)
        self.assertContains(response, "Plan anyway")
        self.assertEqual(ProductionBatch.objects.count(), 0)

    def test_plan_anyway_saves(self):
        response = self.post("51", plan_anyway="on")
        batch = ProductionBatch.objects.get()
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))

    def test_within_can_make_saves_without_tick(self):
        self.post("50")
        self.assertEqual(ProductionBatch.objects.count(), 1)

    def test_other_godown_is_recomputed(self):
        other = factories.warehouse("OTH", "Other godown")
        self.client.force_login(self.supervisor)
        self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.variant.pk),
                "warehouse": str(other.pk),
                "production_date": TODAY.isoformat(),
                "planned_qty": "1",
            },
        )
        self.assertEqual(ProductionBatch.objects.count(), 0)  # other godown has no stock

    def test_plan_page_query_count_is_fixed(self):
        self.client.force_login(self.supervisor)

        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(reverse("production:batch_create")).status_code, 200)
            return len(queries)

        count()  # warm caches
        few = count()
        for n in range(4):
            variant = factories.variant(f"SKU-{n}", D(30 + n))
            recipe = Recipe(
                product_variant=variant, recipe_code="std", output_qty=D("10"), effective_from=LONG_AGO
            )
            assign_recipe_version(recipe)
            recipe.save()
            RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("1"))
            approve_recipe(recipe, user=factories.user(f"u{n}"))
        self.assertEqual(count(), few)

    def test_one_bottle_is_written_in_the_singular(self):
        plan_batch(
            product_variant=self.variant,
            warehouse=self.main,
            production_date=TODAY,
            planned_qty=D("49"),
            user=factories.user("planner"),
        )
        self.client.force_login(self.supervisor)
        page = self.client.get(reverse("production:batch_create"))
        self.assertContains(page, "<td>1 bottle</td>", html=True)
        response = self.post("2")
        self.assertContains(response, "Only 1 bottle can be made with the material in this godown")
        self.assertNotContains(response, "1 bottles")

    def test_plan_anyway_is_offered_only_after_the_capacity_warning(self):
        response = self.post("")
        self.assertNotContains(response, "Plan anyway", status_code=400)
