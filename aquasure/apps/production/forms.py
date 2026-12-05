import uuid
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from apps.catalog.models import ProductVariant
from apps.core.crud import quantity
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.employees.models import WORKING_STATUSES, Employee
from apps.inventory.models import Warehouse, WarehouseType

from .models import QualityParameter, Recipe, RecipeItem

QTY = {"max_digits": 14, "decimal_places": 3}


def _plain(value) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _limits(parameter) -> str:
    if parameter.min_value is None and parameter.max_value is None:
        return "Not set"
    low = _plain(parameter.min_value) if parameter.min_value is not None else "-"
    high = _plain(parameter.max_value) if parameter.max_value is not None else "-"
    return f"{low} to {high}"


class QualityParameterForm(MasterDataForm):
    class Meta:
        model = QualityParameter
        fields = ["code", "name", "unit", "min_value", "max_value", "limit_source", "active"]


class RecipeForm(MasterDataForm):
    class Meta:
        model = Recipe
        fields = ["product_variant", "recipe_code", "output_qty", "effective_from", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product_variant"].queryset = ProductVariant.objects.select_related(
            "product", "capacity_unit"
        )
        self.limit_choices("product_variant", Q(active=True, product__active=True))
        if self.instance.pk:
            # The version belongs to this variant and code.
            self.fields["product_variant"].disabled = True
            self.fields["recipe_code"].disabled = True


class RecipeItemForm(MasterDataForm):
    class Meta:
        model = RecipeItem
        fields = ["raw_material", "quantity_required", "wastage_percent"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("raw_material")


class BaseRecipeItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        kept = [
            f for f in self.forms if (f.instance.pk or f.has_changed()) and not self._should_delete_form(f)
        ]
        if not kept:
            raise forms.ValidationError("Add at least one material.")
        materials = [form.cleaned_data.get("raw_material") for form in kept]
        if len(materials) != len(set(materials)):
            raise forms.ValidationError("Each material can appear only once.")


RecipeItemFormSet = inlineformset_factory(
    Recipe, RecipeItem, form=RecipeItemForm, formset=BaseRecipeItemFormSet, extra=3, can_delete=True
)


class BatchForm(AccessibleErrorsMixin, forms.Form):
    product_variant = forms.ModelChoiceField(
        label="Product",
        queryset=ProductVariant.objects.filter(active=True, product__active=True).select_related(
            "product", "capacity_unit"
        ),
    )
    warehouse = forms.ModelChoiceField(
        label="Godown",
        queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.MAIN),
        help_text="Material is taken from this godown, and good bottles go into it.",
    )
    production_date = forms.DateField(
        label="Date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    planned_qty = forms.DecimalField(label="Bottles to make", min_value=Decimal("0.001"), **QTY)
    supervisor = forms.ModelChoiceField(
        queryset=Employee.objects.filter(employment_status__in=WORKING_STATUSES), required=False
    )
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("production_date", timezone.localdate())
        default = Warehouse.objects.filter(is_default=True).first()
        if default is not None:
            self.initial.setdefault("warehouse", default.pk)


class CompleteBatchForm(AccessibleErrorsMixin, forms.Form):
    """Actual output, actual material use, and quality measurements for one batch."""

    actual_qty = forms.DecimalField(
        label="Bottles made",
        help_text="All bottles filled, good and bad.",
        min_value=Decimal("0.001"),
        **QTY,
    )
    accepted_qty = forms.DecimalField(label="Good bottles (go to stock)", min_value=Decimal("0"), **QTY)
    rejected_qty = forms.DecimalField(label="Bad bottles (kept out of stock)", min_value=Decimal("0"), **QTY)
    completion_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, batch, parameters, **kwargs):
        super().__init__(*args, **kwargs)
        self.batch = batch
        self.rows = list(batch.consumptions.select_related("raw_material__unit"))
        self.parameters = list(parameters)
        self.initial.setdefault("actual_qty", batch.planned_qty)
        for row in self.rows:
            self.fields[f"used_{row.raw_material_id}"] = forms.DecimalField(
                label=f"{row.raw_material} used", min_value=Decimal("0"), initial=row.planned_qty, **QTY
            )
        for parameter in self.parameters:
            self.fields[f"measured_{parameter.pk}"] = forms.DecimalField(
                label=f"{parameter} measured", max_digits=14, decimal_places=4, required=False
            )
            self.fields[f"remarks_{parameter.pk}"] = forms.CharField(
                label=f"{parameter} notes", max_length=255, required=False
            )

    def clean(self):
        cleaned = super().clean()
        actual, accepted, rejected = (
            cleaned.get(name) for name in ("actual_qty", "accepted_qty", "rejected_qty")
        )
        if None not in (actual, accepted, rejected) and accepted + rejected != actual:
            raise forms.ValidationError("Good bottles plus bad bottles must equal bottles made.")
        return cleaned

    def material_rows(self):
        return [
            {
                "material": row.raw_material,
                "planned": f"{quantity(row.planned_qty)} {row.raw_material.unit.symbol}",
                "field": self[f"used_{row.raw_material_id}"],
            }
            for row in self.rows
        ]

    def check_rows(self):
        return [
            {
                "parameter": p,
                "limits": _limits(p),
                "measured": self[f"measured_{p.pk}"],
                "remarks": self[f"remarks_{p.pk}"],
            }
            for p in self.parameters
        ]

    def consumption(self) -> dict[int, Decimal]:
        return {row.raw_material_id: self.cleaned_data[f"used_{row.raw_material_id}"] for row in self.rows}

    def measurements(self):
        for parameter in self.parameters:
            value = self.cleaned_data.get(f"measured_{parameter.pk}")
            if value is not None:
                yield parameter, value, self.cleaned_data.get(f"remarks_{parameter.pk}", "")
