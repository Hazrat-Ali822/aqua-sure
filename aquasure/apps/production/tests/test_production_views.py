"""Production and stock screens over HTTP."""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import MovementType, StockBalance, StockMovement
from apps.production.models import BatchStatus, ProductionBatch, QualityParameter, Recipe, RecipeStatus

D = Decimal


class ProductionScreenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.main = factories.warehouse(is_default=True)
        cls.cap = factories.material()
        cls.bottle = factories.variant()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.supervisor = make_user("supervisor", roles.PRODUCTION_SUPERVISOR)
        cls.ph = QualityParameter.objects.create(code="PH", name="pH", min_value=D("6.5"), max_value=D("8.5"))

    def adjust_in(self, qty="500", cost="2.00", key="11111111-1111-4111-8111-111111111111"):
        self.client.force_login(self.owner)
        data = {
            "warehouse": str(self.main.pk),
            "reason": "opening",
            "movement_date": timezone.localdate().isoformat(),
            "notes": "Opening count",
            "submission_key": key,
        }
        data.update(
            formset_data(
                [{"item": f"m:{self.cap.pk}", "direction": "in", "quantity": qty, "unit_cost": cost}]
            )
        )
        return self.client.post(reverse("inventory:adjustment_create"), data)

    def create_and_approve_recipe(self):
        self.client.force_login(self.supervisor)
        data = {
            "product_variant": str(self.bottle.pk),
            "recipe_code": "std",
            "output_qty": "100",
            "effective_from": "2026-01-01",
            "notes": "",
        }
        data.update(
            formset_data(
                [{"raw_material": str(self.cap.pk), "quantity_required": "100", "wastage_percent": "0"}]
            )
        )
        response = self.client.post(reverse("production:recipe_create"), data)
        recipe = Recipe.objects.get()
        self.assertRedirects(response, reverse("production:recipe_detail", args=[recipe.pk]))
        self.assertEqual(
            self.client.post(reverse("production:recipe_approve", args=[recipe.pk])).status_code, 403
        )
        self.client.force_login(self.owner)
        self.client.post(reverse("production:recipe_approve", args=[recipe.pk]))
        recipe.refresh_from_db()
        self.assertEqual(recipe.status, RecipeStatus.APPROVED)
        return recipe

    def test_opening_stock_adjustment_and_reversal(self):
        response = self.adjust_in()
        movement = StockMovement.objects.get()
        self.assertRedirects(response, reverse("inventory:movement_detail", args=[movement.pk]))
        self.assertEqual(movement.movement_type, MovementType.ADJUSTMENT)
        self.adjust_in()  # same submission key: not posted twice
        self.assertEqual(StockMovement.objects.count(), 1)
        self.client.post(reverse("inventory:movement_reverse", args=[movement.pk]), {"reason": "Wrong count"})
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("0"))
        self.assertTrue(StockMovement.objects.filter(reverses=movement).exists())

    def test_adjustment_requires_cost_when_adding_and_explanation(self):
        self.client.force_login(self.owner)
        data = {
            "warehouse": str(self.main.pk),
            "reason": "opening",
            "movement_date": timezone.localdate().isoformat(),
            "notes": "",
            "submission_key": "22222222-2222-4222-8222-222222222222",
        }
        data.update(
            formset_data([{"item": f"m:{self.cap.pk}", "direction": "in", "quantity": "5", "unit_cost": ""}])
        )
        response = self.client.post(reverse("inventory:adjustment_create"), data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("unit_cost", response.context["formset"].forms[0].errors)
        self.assertIn("notes", response.context["form"].errors)
        self.assertFalse(StockMovement.objects.exists())

    def test_supervisor_cannot_adjust_or_reverse_stock(self):
        self.client.force_login(self.supervisor)
        self.assertEqual(self.client.get(reverse("inventory:adjustment_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:bottle_stock_list")).status_code, 200)

    def test_plan_and_complete_batch(self):
        self.adjust_in()
        self.create_and_approve_recipe()
        self.client.force_login(self.supervisor)
        response = self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": "200",
                "supervisor": "",
                "notes": "",
            },
        )
        batch = ProductionBatch.objects.get()
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        planned_page = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(planned_page, "Available now")
        self.assertEqual([s.state for s in planned_page.context["flow_steps"]], ["done", "now", "later"])
        self.assertContains(planned_page, "Material is ready. When the bottles are made")
        self.assertContains(planned_page, 'id="mark-made"')
        self.assertNotContains(planned_page, "press Mark bottles made")

        form = self.client.get(reverse("production:batch_complete", args=[batch.pk])).context["form"]
        data = {
            "actual_qty": "200",
            "accepted_qty": "198",
            "rejected_qty": "2",
            "completion_key": str(form["completion_key"].value()),
            f"used_{self.cap.pk}": "200",
            f"measured_{self.ph.pk}": "7.1",
            f"remarks_{self.ph.pk}": "",
            "next": reverse("production:batch_detail", args=[batch.pk]),
        }
        response = self.client.post(reverse("production:batch_complete", args=[batch.pk]), data)
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.COMPLETED)
        self.assertEqual(StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand, D("198"))
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("300"))
        detail = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(detail, "Cost per good bottle")
        self.assertContains(detail, "Pass")
        self.assertEqual([s.state for s in detail.context["flow_steps"]], ["done", "done", "done"])
        self.assertContains(detail, "Done. 198 good bottles were added to inventory.")

    def test_recipe_page_points_to_approval_and_then_to_making_bottles(self):
        self.create_and_approve_recipe()
        recipe = Recipe.objects.get()
        page = self.client.get(reverse("production:recipe_detail", args=[recipe.pk]))
        self.assertEqual([s.state for s in page.context["flow_steps"]], ["done", "done", "now"])
        self.assertContains(page, "Plan bottles under Make bottles")

    def test_a_batch_short_of_material_says_so_and_offers_to_order(self):
        self.create_and_approve_recipe()
        self.client.force_login(self.owner)
        self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": "200",
                "plan_anyway": "on",
            },
        )
        batch = ProductionBatch.objects.get()
        page = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(page, "Not enough")
        self.assertContains(page, reverse("purchases:purchase_create"))

    def test_batch_pages_use_plain_words(self):
        self.adjust_in()
        self.create_and_approve_recipe()
        self.client.force_login(self.supervisor)
        plan_page = self.client.get(reverse("production:batch_create"))
        self.assertContains(
            plan_page, "The recipe in use on this date decides how much material each bottle needs."
        )
        self.assertNotContains(plan_page, "approved recipe in effect")
        self.assertContains(
            plan_page,
            'class="account-link topbar-back" href="'
            + reverse("production:batch_list")
            + '">&larr; Make bottles</a>',
        )
        self.assertNotContains(plan_page, "Production batches")
        response = self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": "200",
            },
            follow=True,
        )
        batch = ProductionBatch.objects.get()
        self.assertContains(response, f"Plan {batch.batch_number} saved.")
        self.assertNotContains(response, "planned.")
        self.assertContains(
            response,
            'class="account-link topbar-back" href="'
            + reverse("production:batch_list")
            + '">&larr; Make bottles</a>',
        )
        for text in ("Godown", "Should make", "Should use"):
            self.assertContains(response, text)
        for text in ("Warehouse", "Planned output", ">Planned</th>"):
            self.assertNotContains(response, text)

        form = self.client.get(reverse("production:batch_complete", args=[batch.pk])).context["form"]
        # The planned number is offered as a whole number, so sending it back unchanged is accepted.
        self.assertEqual(str(form["actual_qty"].value()), "200")
        done = self.client.post(
            reverse("production:batch_complete", args=[batch.pk]),
            {
                "actual_qty": "200",
                "accepted_qty": "198",
                "rejected_qty": "2",
                "completion_key": str(form["completion_key"].value()),
                f"used_{self.cap.pk}": "200",
            },
            follow=True,
        )
        self.assertContains(done, f"Bottles saved and added to inventory ({batch.batch_number}).")
        self.assertNotContains(done, "completed and posted")
        for text in ("Made", "Good", "Bad", "Cost per good bottle", "Material cost", "Used", "Cost each"):
            self.assertContains(done, text)
        for text in (
            "Actual output",
            "Accepted",
            "Rejected",
            "Cost per accepted unit",
            "Unit cost",
            ">Actual<",
        ):
            self.assertNotContains(done, text)
        # Cost per good bottle and cost each are shown with 2 decimals (400.00 / 198 = 2.0202...).
        self.assertContains(done, "PKR 2.02")
        self.assertNotContains(done, "2.0202")
        self.assertNotContains(done, "2.0000")
        batch.refresh_from_db()
        self.assertEqual(batch.unit_cost.as_tuple().exponent, -4)  # stored value is unchanged

    def test_unreconciled_output_is_rejected_on_the_form(self):
        self.adjust_in()
        self.create_and_approve_recipe()
        self.client.force_login(self.supervisor)
        self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": "10",
            },
        )
        batch = ProductionBatch.objects.get()
        data = {
            "actual_qty": "10",
            "accepted_qty": "9",
            "rejected_qty": "0",
            "completion_key": "33333333-3333-4333-8333-333333333333",
            f"used_{self.cap.pk}": "10",
        }
        response = self.client.post(reverse("production:batch_complete", args=[batch.pk]), data)
        self.assertContains(
            response, "Good bottles plus bad bottles must equal bottles made.", status_code=400
        )
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)

    def plan_for_completion(self, qty="200"):
        self.adjust_in()
        self.create_and_approve_recipe()
        self.client.force_login(self.supervisor)
        self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": qty,
            },
        )
        return ProductionBatch.objects.get()

    def complete(self, batch, **fields):
        data = {
            "completion_key": "44444444-4444-4444-8444-444444444444",
            f"used_{self.cap.pk}": str(batch.planned_qty),
            **fields,
        }
        return self.client.post(reverse("production:batch_complete", args=[batch.pk]), data)

    def test_confirming_bottles_made_alone_puts_them_all_into_inventory(self):
        batch = self.plan_for_completion()
        response = self.complete(batch, actual_qty="200")
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual((batch.accepted_qty, batch.rejected_qty), (D("200"), D("0")))
        self.assertEqual(StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand, D("200"))
        detail = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(detail, "Added to inventory")
        self.assertContains(detail, f"200 bottles in {self.main}")

    def test_bad_bottles_alone_leave_the_rest_as_good(self):
        batch = self.plan_for_completion()
        self.complete(batch, actual_qty="200", rejected_qty="5")
        batch.refresh_from_db()
        self.assertEqual((batch.accepted_qty, batch.rejected_qty), (D("195"), D("5")))
        self.assertEqual(StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand, D("195"))

    def test_more_bad_bottles_than_bottles_made_is_refused(self):
        batch = self.plan_for_completion()
        response = self.complete(batch, actual_qty="200", rejected_qty="201")
        self.assertContains(response, "Bad bottles cannot be more than bottles made.", status_code=400)
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)
        self.assertFalse(StockBalance.objects.filter(product_variant=self.bottle).exists())

    def test_a_bad_entry_in_good_or_bad_is_reported_not_a_server_error(self):
        batch = self.plan_for_completion()
        for field, value in (
            ("rejected_qty", "-1"),
            ("rejected_qty", "2.5"),
            ("rejected_qty", "abc"),
            ("accepted_qty", "-1"),
            ("accepted_qty", "2.5"),
        ):
            with self.subTest(field=field, value=value):
                response = self.complete(batch, actual_qty="200", **{field: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.context["form"].errors)
                batch.refresh_from_db()
                self.assertEqual(batch.status, BatchStatus.PLANNED)

    def test_good_bottles_alone_leave_the_rest_as_bad(self):
        batch = self.plan_for_completion()
        self.complete(batch, actual_qty="200", accepted_qty="195")
        batch.refresh_from_db()
        self.assertEqual((batch.accepted_qty, batch.rejected_qty), (D("195"), D("5")))
        self.assertEqual(StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand, D("195"))

    def test_more_good_bottles_than_bottles_made_is_refused(self):
        batch = self.plan_for_completion()
        response = self.complete(batch, actual_qty="200", accepted_qty="201")
        self.assertContains(response, "Good bottles cannot be more than bottles made.", status_code=400)
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)

    def test_the_complete_page_says_the_bottles_go_to_inventory_by_themselves(self):
        batch = self.plan_for_completion()
        page = self.client.get(reverse("production:batch_complete", args=[batch.pk]))
        self.assertContains(page, "puts the good bottles into Inventory by itself")
        self.assertContains(
            page, "Leave empty if all the bottles made are good, or if you filled in the bad ones."
        )

    def test_batch_without_recipe_shows_error(self):
        self.client.force_login(self.supervisor)
        response = self.client.post(
            reverse("production:batch_create"),
            {
                "product_variant": str(self.bottle.pk),
                "warehouse": str(self.main.pk),
                "production_date": timezone.localdate().isoformat(),
                "planned_qty": "10",
            },
        )
        self.assertContains(response, "No approved recipe", status_code=400)

    def test_approved_recipe_is_locked(self):
        recipe = self.create_and_approve_recipe()
        self.client.force_login(self.supervisor)
        response = self.client.get(reverse("production:recipe_update", args=[recipe.pk]))
        self.assertRedirects(response, reverse("production:recipe_detail", args=[recipe.pk]))
        response = self.client.post(reverse("production:recipe_new_version", args=[recipe.pk]))
        draft = Recipe.objects.get(version=2)
        self.assertRedirects(response, reverse("production:recipe_detail", args=[draft.pk]))
