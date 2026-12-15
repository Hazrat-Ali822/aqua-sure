"""Bottles enter inventory only when Bottles made is saved; they cannot be added by hand."""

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


class AdjustStockForBottlesTests(TestCase):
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

    def adjust(self, item, direction, quantity="5", cost=""):
        data = {
            "warehouse": str(self.main.pk),
            "reason": "count",
            "movement_date": timezone.localdate().isoformat(),
            "notes": "Count sheet 1",
            "submission_key": str(uuid.uuid4()),
        }
        data.update(
            formset_data([{"item": item, "direction": direction, "quantity": quantity, "unit_cost": cost}])
        )
        return self.client.post(reverse("inventory:adjustment_create"), data)

    def bottles_on_hand(self):
        return StockBalance.objects.get(product_variant=self.bottle).quantity_on_hand

    def test_bottles_cannot_be_added_by_hand(self):
        movements = StockMovement.objects.count()
        response = self.adjust(f"v:{self.bottle.pk}", "in", cost="10")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.context["formset"].forms[0].errors["item"], [BOTTLES_COME_FROM_PRODUCTION])
        self.assertContains(response, "They go into Bottle inventory by themselves", status_code=400)
        self.assertEqual(StockMovement.objects.count(), movements)
        self.assertEqual(self.bottles_on_hand(), D("50"))

    def test_broken_or_lost_bottles_can_still_be_removed(self):
        response = self.adjust(f"v:{self.bottle.pk}", "out", quantity="3")
        movement = StockMovement.objects.latest("pk")
        self.assertRedirects(response, reverse("inventory:movement_detail", args=[movement.pk]))
        self.assertEqual(self.bottles_on_hand(), D("47"))

    def test_materials_can_still_be_added_by_hand(self):
        response = self.adjust(f"m:{self.cap.pk}", "in", quantity="500", cost="2")
        movement = StockMovement.objects.latest("pk")
        self.assertRedirects(response, reverse("inventory:movement_detail", args=[movement.pk]))
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("500"))

    def test_the_bottle_page_offers_removing_and_says_where_bottles_come_from(self):
        page = self.client.get(reverse("inventory:bottle_stock_list"))
        self.assertContains(page, reverse("inventory:adjustment_create"))
        self.assertContains(page, "Remove bottles")
        self.assertNotContains(page, "Adjust stock")
        self.assertContains(page, "Bottles come in by themselves when Bottles made is saved")
        self.assertContains(self.client.get(reverse("inventory:material_stock_list")), "Adjust stock")

    def test_the_adjust_page_tells_people_bottles_only_come_from_bottles_made(self):
        page = self.client.get(reverse("inventory:adjustment_create"))
        self.assertContains(page, "Bottles can only be removed here")
