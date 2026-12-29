"""Typing a material quantity in kg: converted to pieces by the weight of one piece."""

from decimal import Decimal

from django.test import TestCase

from apps.catalog.models import UnitType
from apps.core.tests import factories
from apps.inventory.stock_forms import MATERIALS, AdjustmentLineForm
from apps.materials.entry_units import KILOGRAMS, NO_PIECE_WEIGHT_MESSAGE, PIECES, to_stock_quantity
from apps.materials.forms import RawMaterialForm
from apps.production.forms import RecipeItemForm
from apps.purchases.forms import PurchaseItemForm


def cap(weight="2.5"):
    material = factories.material()
    material.piece_weight_grams = Decimal(weight) if weight else None
    material.save()
    return material


class ConversionTests(TestCase):
    def test_kg_becomes_whole_pieces(self):
        # 1 kg of 2.5 g caps is 400 caps.
        self.assertEqual(to_stock_quantity(cap(), Decimal("1"), KILOGRAMS), (Decimal("400"), None))

    def test_a_fraction_of_a_piece_is_rounded_to_the_unit(self):
        # 1 kg of 3 g caps is 333.33 caps, kept as 333.
        self.assertEqual(to_stock_quantity(cap("3"), Decimal("1"), KILOGRAMS)[0], Decimal("333"))

    def test_pieces_are_left_alone(self):
        material = cap()
        self.assertEqual(to_stock_quantity(material, Decimal("7"), PIECES), (Decimal("7"), None))
        self.assertEqual(to_stock_quantity(material, Decimal("7"), None), (Decimal("7"), None))

    def test_kg_needs_a_piece_weight(self):
        self.assertEqual(
            to_stock_quantity(cap(None), Decimal("1"), KILOGRAMS), (Decimal("1"), NO_PIECE_WEIGHT_MESSAGE)
        )

    def test_kg_is_refused_for_a_material_not_counted_in_pieces(self):
        litre = factories.unit("kgm", "Kilogram stock", UnitType.MASS, decimal_places=3)
        material = cap()
        material.unit = litre
        self.assertEqual(to_stock_quantity(material, Decimal("1"), KILOGRAMS)[1], NO_PIECE_WEIGHT_MESSAGE)


class MaterialFormTests(TestCase):
    def test_piece_weight_must_be_positive(self):
        piece = factories.unit()
        data = {"material_code": "M-1", "name": "Cap", "unit": piece.pk, "minimum_stock": "0", "active": "on"}
        self.assertTrue(RawMaterialForm(data={**data, "piece_weight_grams": "2.5"}).is_valid())
        self.assertFalse(RawMaterialForm(data={**data, "piece_weight_grams": "0"}).is_valid())


class OrderLineTests(TestCase):
    def form(self, material, qty, unit):
        return PurchaseItemForm(
            data={
                "raw_material": material.pk,
                "ordered_qty": qty,
                "ordered_qty_unit": unit,
                "unit_price": "1.5",
                "discount": "0",
                "tax": "0",
            }
        )

    def test_kg_is_saved_as_pieces(self):
        form = self.form(cap(), "2", KILOGRAMS)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ordered_qty"], Decimal("800"))

    def test_pieces_are_saved_as_typed(self):
        form = self.form(cap(), "800", PIECES)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ordered_qty"], Decimal("800"))

    def test_kg_without_piece_weight_is_an_error(self):
        form = self.form(cap(None), "2", KILOGRAMS)
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["ordered_qty"], [NO_PIECE_WEIGHT_MESSAGE])


class RecipeLineTests(TestCase):
    def test_kg_is_saved_as_pieces(self):
        form = RecipeItemForm(
            data={
                "raw_material": cap().pk,
                "quantity_required": "0.5",
                "quantity_required_unit": KILOGRAMS,
                "wastage_percent": "0",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["quantity_required"], Decimal("200"))


class AdjustmentLineTests(TestCase):
    def test_kg_is_saved_as_pieces(self):
        material = cap()
        form = AdjustmentLineForm(
            data={
                "item": f"m:{material.pk}",
                "direction": "in",
                "quantity": "1",
                "quantity_unit": KILOGRAMS,
                "unit_cost": "0.5",
            },
            choices=[(f"m:{material.pk}", str(material))],
            kind=MATERIALS,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["quantity"], Decimal("400"))
