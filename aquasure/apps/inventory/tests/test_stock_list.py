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

    def statuses(self, url_name="inventory:bottle_stock_list", query=""):
        response = self.client.get(reverse(url_name) + query)
        self.assertEqual(response.status_code, 200)
        return {(row[0], row[1]): row[-1] for row in (r["cells"] for r in response.context["rows"])}

    def test_only_a_main_godown_is_judged_against_the_minimum(self):
        statuses = self.statuses()
        bottle = str(self.bottle)
        self.assertEqual(statuses[(bottle, "Main godown")], "Below minimum")
        self.assertEqual(statuses[(bottle, "Damaged godown")], "—")
        self.assertEqual(statuses[(bottle, self.van.name)], "—")
        self.assertEqual(self.statuses("inventory:material_stock_list")[(str(self.cap), "Main godown")], "OK")

    def test_the_below_minimum_filter_leaves_out_damaged_and_vehicle_stock(self):
        statuses = self.statuses(query="?level=below")
        self.assertEqual(list(statuses), [(str(self.bottle), "Main godown")])

    def test_each_page_lists_only_its_own_kind_of_item(self):
        bottles = {item for item, _godown in self.statuses()}
        materials = {item for item, _godown in self.statuses("inventory:material_stock_list")}
        self.assertEqual(bottles, {str(self.bottle)})
        self.assertEqual(materials, {str(self.cap)})

    def test_the_material_page_shows_the_unit_and_the_bottle_page_does_not_search_materials(self):
        response = self.client.get(reverse("inventory:material_stock_list"))
        self.assertContains(response, "<h1")
        self.assertContains(response, "Material in godown")
        self.assertEqual(
            [r["cells"][2] for r in response.context["rows"]],
            [f"500 {self.cap.unit.symbol}"],
        )
        found = self.client.get(reverse("inventory:bottle_stock_list") + "?q=cap")
        self.assertEqual(list(found.context["rows"]), [])

    def test_the_old_stock_address_goes_to_the_bottles_page(self):
        response = self.client.get("/app/inventory/stock/?level=below")
        self.assertRedirects(
            response, reverse("inventory:bottle_stock_list") + "?level=below", fetch_redirect_response=False
        )

    def test_each_page_has_its_own_adjust_form_on_the_page(self):
        links = {
            "inventory:bottle_stock_list": ("inventory:bottle_removal_create", "inventory:adjustment_create"),
            "inventory:material_stock_list": (
                "inventory:adjustment_create",
                "inventory:bottle_removal_create",
            ),
        }
        for url_name, (own, other) in links.items():
            with self.subTest(url_name):
                response = self.client.get(reverse(url_name))
                self.assertContains(response, f'action="{reverse(own)}"')
                self.assertNotContains(response, f'action="{reverse(other)}"')
                self.assertContains(response, 'id="adjust-stock"')
