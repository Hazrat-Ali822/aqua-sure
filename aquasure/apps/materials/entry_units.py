"""Typing a material quantity in pieces or in kilograms.

Stock is always kept in the material's own unit (pieces for caps and labels). A material that has a
piece weight can also be entered by weight; the weight is turned into pieces here, once, before
anything is validated or saved.
"""

from decimal import ROUND_HALF_UP, Decimal

from django import forms

from apps.catalog.models import UnitType

PIECES = "pieces"
KILOGRAMS = "kg"
GRAMS_PER_KILOGRAM = Decimal("1000")
ENTRY_UNIT_CHOICES = ((PIECES, "Pieces"), (KILOGRAMS, "Kg"))
NO_PIECE_WEIGHT_MESSAGE = (
    "This material has no weight per piece yet. Add it on the material page, or enter pieces."
)


def entry_unit_field(label: str = "In") -> forms.ChoiceField:
    """The pieces / kg drop-down shown next to a quantity."""
    return forms.ChoiceField(
        label=label,
        choices=ENTRY_UNIT_CHOICES,
        initial=PIECES,
        required=False,
        help_text="Choose Kg to type the weight instead of the number of pieces.",
    )


def to_stock_quantity(material, value: Decimal, entry_unit: str):
    """Return ``(quantity in the material's own unit, error message or None)``."""
    if value is None or entry_unit != KILOGRAMS:
        return value, None
    if material is None:
        return value, None
    if material.unit.unit_type != UnitType.COUNT or not material.piece_weight_grams:
        return value, NO_PIECE_WEIGHT_MESSAGE
    pieces = value * GRAMS_PER_KILOGRAM / material.piece_weight_grams
    step = Decimal(1).scaleb(-material.unit.decimal_places)
    return pieces.quantize(step, rounding=ROUND_HALF_UP), None


def convert_field(form, material, field_name: str, unit_field_name: str) -> None:
    """Replace ``cleaned_data[field_name]`` by its quantity in stock units, or attach the error."""
    value = form.cleaned_data.get(field_name)
    if value is None:
        return
    converted, error = to_stock_quantity(material, value, form.cleaned_data.get(unit_field_name) or PIECES)
    if error:
        form.add_error(field_name, error)
    else:
        form.cleaned_data[field_name] = converted
