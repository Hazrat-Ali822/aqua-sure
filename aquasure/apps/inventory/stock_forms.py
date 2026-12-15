"""Forms for entering stock adjustments (opening stock, count corrections, damage, loss).

Materials can be added or removed. Bottles can only be removed: they come into inventory when a
production batch is completed.
"""

import uuid
from decimal import Decimal

from django import forms
from django.forms import formset_factory
from django.utils import timezone

from apps.catalog.models import ProductVariant
from apps.core.forms import AccessibleErrorsMixin
from apps.core.numbers import is_whole
from apps.materials.models import RawMaterial

from .models import AdjustmentReason, Warehouse

DIRECTION_IN = "in"
DIRECTION_OUT = "out"

BOTTLES_COME_FROM_PRODUCTION = (
    "Bottles cannot be added here. They go into Bottle inventory by themselves when you "
    "save Bottles made. You can still remove broken or lost bottles."
)


def item_choices() -> list:
    """Grouped choices: products as ``v:<id>`` and raw materials as ``m:<id>`` (active only)."""
    variants = ProductVariant.objects.filter(active=True, product__active=True).select_related(
        "product", "capacity_unit"
    )
    materials = RawMaterial.objects.filter(active=True).select_related("unit")
    return [
        ("", "---------"),
        ("Products", [(f"v:{v.pk}", str(v)) for v in variants]),
        ("Raw materials", [(f"m:{m.pk}", f"{m} [{m.unit.symbol}]") for m in materials]),
    ]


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
    unit_cost = forms.DecimalField(
        label="Unit cost (PKR)",
        max_digits=16,
        decimal_places=4,
        min_value=Decimal("0"),
        required=False,
        help_text="Needed when adding stock.",
    )

    def __init__(self, *args, choices=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].choices = choices or []

    def clean(self):
        cleaned = super().clean()
        value = cleaned.get("item")
        if value:
            cleaned["stock_item"] = resolve_item(value)
            if cleaned["stock_item"] is None:
                self.add_error("item", "Choose an active product or raw material.")
            elif isinstance(cleaned["stock_item"], ProductVariant):
                if cleaned.get("direction") == DIRECTION_IN:
                    self.add_error("item", BOTTLES_COME_FROM_PRODUCTION)
                elif not is_whole(cleaned.get("quantity") or 0):
                    self.add_error(
                        "quantity", "Enter a whole number: bottles and packs are counted one by one."
                    )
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
