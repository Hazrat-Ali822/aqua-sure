"""Bottles enter inventory only when they are saved under Make bottles; they cannot be added by hand.

Stock adjusts materials (add or remove); Inventory only removes bottles, on its own page.
"""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import AdjustmentReason, StockBalance, StockMovement
from apps.inventory.services import StockLine, post_adjustment
from apps.inventory.stock_forms import BOTTLES_COME_FROM_PRODUCTION

D = Decimal


class AdjustStockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.main = factories.warehouse(is_default=True)
        cls.cap = factories.material()
        cls.bottle = factories.variant()
        post_adjustment(
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("50"), unit_cost=D("10"))],
            user=cls.owner,
            movement_date=timezone.localdate(),
            reason=AdjustmentReason.OPENING,
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def post(self, url_name, row, reason="count"):
        data = {
            "warehouse": str(self.main.pk),
            "reason": reason,
            "movement_date": timezone.localdate().isoformat(),
            "notes": "Count sheet 1",
            "submission_key": str(uuid.uuid4()),
        }
        data.update(formset_data([row]))
        return self.client.post(reverse(url_name), data)

    def bottles_on_hand(self):
        return StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand

    # ---- Stock: materials only ------------------------------------------------------------------

    def test_the_stock_form_offers_materials_and_no_bottles(self):
        page = self.client.get(reverse("inventory:adjustment_create"))
        self.assertContains(page, f"m:{self.cap.pk}")
        self.assertNotContains(page, f"v:{self.bottle.pk}")
        self.assertContains(page, "Add to stock")

    def test_a_bottle_cannot_be_adjusted_on_the_stock_form(self):
        movements = StockMovement.objects.count()
        for direction in ("in", "out"):
            with self.subTest(direction=direction):
                response = self.post(
                    "inventory:adjustment_create",
                    {
                        "item": f"v:{self.bottle.pk}",
                        "direction": direction,
                        "quantity": "5",
                        "unit_cost": "10",
                    },
                )
                self.assertEqual(response.status_code, 400)
                errors = response.context["formset"].forms[0].errors["item"]
                self.assertEqual(errors, [BOTTLES_COME_FROM_PRODUCTION])
                self.assertEqual(StockMovement.objects.count(), movements)
                self.assertEqual(self.bottles_on_hand(), D("50"))

    def test_materials_can_still_be_added_by_hand(self):
        row = {"item": f"m:{self.cap.pk}", "direction": "in", "quantity": "500", "unit_cost": "2"}
        response = self.post("inventory:adjustment_create", row)
        movement = StockMovement.objects.latest("pk")
        self.assertRedirects(response, reverse("inventory:movement_detail", args=[movement.pk]))
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("500"))

    # ---- Inventory: bottles can only be removed -------------------------------------------------

    def test_the_bottle_form_offers_bottles_only_and_no_adding(self):
        page = self.client.get(reverse("inventory:bottle_removal_create"))
        self.assertContains(page, f"v:{self.bottle.pk}")
        self.assertNotContains(page, f"m:{self.cap.pk}")
        for text in ("Add to stock", "Unit cost", "Opening stock", "Raw materials"):
            self.assertNotContains(page, text)
        self.assertContains(page, "<h1")
        self.assertContains(page, "Remove bottles")
        self.assertContains(page, "they cannot be added here")

    def test_broken_or_lost_bottles_can_be_removed(self):
        response = self.post(
            "inventory:bottle_removal_create", {"item": f"v:{self.bottle.pk}", "quantity": "3"}, "damage"
        )
        movement = StockMovement.objects.latest("pk")
        self.assertRedirects(response, reverse("inventory:movement_detail", args=[movement.pk]))
        self.assertEqual(self.bottles_on_hand(), D("47"))
        self.assertEqual(movement.reason, "damage")
        self.assertContains(self.client.get(reverse("inventory:movement_detail", args=[movement.pk])), "47")

    def test_the_bottle_form_never_adds_even_if_a_direction_is_sent(self):
        self.post(
            "inventory:bottle_removal_create",
            {"item": f"v:{self.bottle.pk}", "direction": "in", "quantity": "5", "unit_cost": "10"},
        )
        self.assertEqual(self.bottles_on_hand(), D("45"))

    def test_the_bottle_form_refuses_materials_decimals_and_opening_stock(self):
        movements = StockMovement.objects.count()
        for row, field in (
            ({"item": f"m:{self.cap.pk}", "quantity": "5"}, "item"),
            ({"item": f"v:{self.bottle.pk}", "quantity": "2.5"}, "quantity"),
        ):
            with self.subTest(field=field):
                response = self.post("inventory:bottle_removal_create", row)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.context["formset"].forms[0].errors)
        opening = self.post(
            "inventory:bottle_removal_create", {"item": f"v:{self.bottle.pk}", "quantity": "5"}, "opening"
        )
        self.assertEqual(opening.status_code, 400)
        self.assertIn("reason", opening.context["form"].errors)
        self.assertEqual(StockMovement.objects.count(), movements)
        self.assertEqual(self.bottles_on_hand(), D("50"))

    def test_the_bottle_pages_say_where_bottles_come_from(self):
        page = self.client.get(reverse("inventory:bottle_stock_list"))
        self.assertContains(page, reverse("inventory:bottle_removal_create"))
        self.assertContains(page, "Remove bottles")
        self.assertNotContains(page, "Adjust stock")
        self.assertContains(page, "Bottles come in by themselves when they are saved under Make bottles")
        stock = self.client.get(reverse("inventory:material_stock_list"))
        self.assertContains(stock, "Adjust stock")
        self.assertContains(stock, reverse("inventory:adjustment_create"))
