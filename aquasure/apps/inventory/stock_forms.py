"""Forms for entering stock adjustments (opening stock, count corrections, damage, loss).

There are two: one for materials (Stock), which can add or remove, and one for ready bottles
(Inventory), with one page to add and one to remove. Bottles also come into inventory by themselves
when a production batch is completed.
"""

import uuid
from decimal import Decimal

from django import forms
from django.forms import formset_factory
from django.utils import timezone

from apps.catalog.models import ProductVariant
from apps.core.forms import AccessibleErrorsMixin
from apps.core.numbers import is_whole
from apps.materials.entry_units import convert_field, entry_unit_field
from apps.materials.models import RawMaterial

from .models import AdjustmentReason, Warehouse

DIRECTION_IN = "in"
DIRECTION_OUT = "out"

MATERIALS = "materials"
BOTTLES = "bottles"

BOTTLES_COME_FROM_PRODUCTION = (
    "Choose a material. Bottles are not added here: they go into Inventory by themselves when you save "
    "them under Make bottles, or you can use Add bottles on the Inventory page."
)
# Only the reasons that make sense for bottles found or already filled. Opening stock comes first:
# it is not counted as a gain in the profit figures.
ADD_BOTTLE_REASONS = (
    (AdjustmentReason.OPENING.value, "Filled before we started using the system"),
    (AdjustmentReason.COUNT.value, "Counting found more bottles"),
)


def item_choices(kind: str = MATERIALS) -> list:
    """Active raw materials as ``m:<id>``, or active bottle sizes as ``v:<id>``."""
    if kind == BOTTLES:
        variants = ProductVariant.objects.filter(active=True, product__active=True).select_related(
            "product", "capacity_unit"
        )
        return [("", "---------"), *((f"v:{v.pk}", str(v)) for v in variants)]
    materials = RawMaterial.objects.filter(active=True).select_related("unit")
    return [("", "---------"), *((f"m:{m.pk}", f"{m} [{m.unit.symbol}]") for m in materials)]


def resolve_item(value: str):
    kind, _, pk = value.partition(":")
    model = {"v": ProductVariant, "m": RawMaterial}.get(kind)
    if model is None or not pk.isdigit():
        return None
    return model.objects.filter(pk=int(pk), active=True).first()


class AdjustmentForm(AccessibleErrorsMixin, forms.Form):
    warehouse = forms.ModelChoiceField(queryset=Warehouse.objects.filter(active=True))
    reason = forms.ChoiceField(choices=AdjustmentReason.choices)
    movement_date = forms.DateField(
        label="Date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    notes = forms.CharField(
        label="Explanation",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Why the stock changed, for example the count sheet number.",
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, kind=MATERIALS, adding=False, **kwargs):
        super().__init__(*args, **kwargs)
        if adding:
            self.fields["reason"].choices = ADD_BOTTLE_REASONS
        elif kind == BOTTLES:
            # "Opening stock" adds stock, so it is not offered for removing it.
            self.fields["reason"].choices = [c for c in AdjustmentReason.choices if c[0] != "opening"]
            self.initial.setdefault("reason", AdjustmentReason.DAMAGE)

    def clean_movement_date(self):
        value = self.cleaned_data["movement_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The date cannot be in the future.")
        return value


class AdjustmentLineForm(AccessibleErrorsMixin, forms.Form):
    item = forms.ChoiceField(choices=[])
    direction = forms.ChoiceField(
        choices=((DIRECTION_IN, "Add to stock"), (DIRECTION_OUT, "Remove from stock")), initial=DIRECTION_IN
    )
    quantity = forms.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0.001"))
    quantity_unit = entry_unit_field()
    unit_cost = forms.DecimalField(
        label="Unit cost (PKR)",
        max_digits=16,
        decimal_places=4,
        min_value=Decimal("0"),
        required=False,
        help_text="Needed when adding stock. The cost of one piece (or one stock unit), even if you type kg.",
    )

    def __init__(self, *args, choices=None, kind=MATERIALS, adding=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        self.adding = adding
        item = self.fields["item"]
        item.choices = choices or []
        if kind == BOTTLES:
            # The page decides the direction. Only adding needs a cost.
            del self.fields["direction"]
            del self.fields["quantity_unit"]
            if adding:
                cost = self.fields["unit_cost"]
                cost.label = "Cost of one bottle (PKR)"
                cost.help_text = 'See "Cost per good bottle" on your last Make bottles batch.'
            else:
                del self.fields["unit_cost"]
            item.error_messages["invalid_choice"] = "Choose a bottle size."
        else:
            item.error_messages["invalid_choice"] = BOTTLES_COME_FROM_PRODUCTION

    def clean(self):
        cleaned = super().clean()
        if self.kind == BOTTLES:
            cleaned["direction"] = DIRECTION_IN if self.adding else DIRECTION_OUT
        value = cleaned.get("item")
        if value:
            cleaned["stock_item"] = resolve_item(value)
            if cleaned["stock_item"] is None:
                self.add_error("item", "Choose an active bottle size or material.")
            elif self.kind == MATERIALS:
                convert_field(self, cleaned["stock_item"], "quantity", "quantity_unit")
            elif self.kind == BOTTLES and not is_whole(cleaned.get("quantity") or 0):
                self.add_error("quantity", "Enter a whole number: bottles and packs are counted one by one.")
        if cleaned.get("direction") == DIRECTION_IN and cleaned.get("unit_cost") is None:
            self.add_error("unit_cost", "Enter the unit cost of the stock being added.")
        return cleaned


class BaseAdjustmentLineFormSet(forms.BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not any(form.cleaned_data.get("stock_item") for form in self.forms):
            raise forms.ValidationError("Add at least one item.")


AdjustmentLineFormSet = formset_factory(AdjustmentLineForm, formset=BaseAdjustmentLineFormSet, extra=5)
