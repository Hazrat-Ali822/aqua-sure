"""The stock list's Status column and its "Below minimum" filter."""

from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.inventory.models import StockBalance, WarehouseType


class StockListStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.main = factories.warehouse("MAIN", "Main godown")
        cls.damaged = factories.warehouse("DMG", "Damaged godown", warehouse_type=WarehouseType.DAMAGED)
        cls.van = factories.vehicle_location()
        cls.cap = factories.material("CAP", "Bottle cap", minimum=D("100"))
        cls.bottle = factories.variant()
        cls.bottle.min_stock = D("100")
        cls.bottle.save(update_fields=["min_stock"])
        for warehouse in (cls.main, cls.damaged, cls.van):
            StockBalance.objects.create(
                warehouse=warehouse,
                product_variant=cls.bottle,
                quantity_on_hand=D("5"),
                total_value=D("50"),
                average_cost=D("10"),
            )
        StockBalance.objects.create(
            warehouse=cls.main,
            raw_material=cls.cap,
            quantity_on_hand=D("500"),
            total_value=D("500"),
            average_cost=D("1"),
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def statuses(self, query=""):
        response = self.client.get(reverse("inventory:balance_list") + query)
        self.assertEqual(response.status_code, 200)
        return {(row[0], row[2]): row[-1] for row in (r["cells"] for r in response.context["rows"])}

    def test_only_a_main_godown_is_judged_against_the_minimum(self):
        statuses = self.statuses()
        bottle = str(self.bottle)
        self.assertEqual(statuses[(bottle, "Main godown")], "Below minimum")
        self.assertEqual(statuses[(bottle, "Damaged godown")], "—")
        self.assertEqual(statuses[(bottle, self.van.name)], "—")
        self.assertEqual(statuses[(str(self.cap), "Main godown")], "OK")

    def test_the_below_minimum_filter_leaves_out_damaged_and_vehicle_stock(self):
        statuses = self.statuses("?level=below")
        self.assertEqual(list(statuses), [(str(self.bottle), "Main godown")])
