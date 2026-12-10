"""Raw material form: quantities follow the decimals their unit allows."""

from django.test import TestCase

from apps.catalog.models import UnitType
from apps.core.tests import factories
from apps.materials.forms import RawMaterialForm


class MinimumStockTests(TestCase):
    def form(self, unit, minimum):
        return RawMaterialForm(
            data={
                "material_code": "M-1",
                "name": "Test material",
                "unit": unit.pk,
                "minimum_stock": minimum,
                "active": "on",
            }
        )

    def test_pieces_take_whole_numbers_only(self):
        piece = factories.unit()
        form = self.form(piece, "2.5")
        self.assertFalse(form.is_valid())
        self.assertIn("enter a whole number", form.errors["minimum_stock"][0])
        self.assertTrue(self.form(piece, "200").is_valid())

    def test_weighed_items_take_the_decimals_of_their_unit(self):
        kg = factories.unit("kg", "Kilogram", UnitType.MASS, decimal_places=2)
        self.assertTrue(self.form(kg, "2.5").is_valid())
        form = self.form(kg, "2.555")
        self.assertFalse(form.is_valid())
        self.assertIn("at most 2 decimal places", form.errors["minimum_stock"][0])

    def test_minimum_stock_cannot_be_below_zero(self):
        self.assertFalse(self.form(factories.unit(), "-1").is_valid())

    def test_dropdowns_ask_to_choose_and_arrows_step_by_one(self):
        form = RawMaterialForm()
        self.assertEqual(form.fields["unit"].empty_label, "Choose a unit")
        self.assertEqual(form.fields["category"].empty_label, "Choose a category")
        self.assertEqual(form.fields["minimum_stock"].widget.attrs["step"], "any")
