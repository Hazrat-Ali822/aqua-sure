import uuid
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from apps.catalog.forms import require_whole_if_counted
from apps.catalog.models import ProductVariant
from apps.core.crud import quantity
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.core.numbers import round_quantity
from apps.employees.models import WORKING_STATUSES, Employee
from apps.inventory.models import Warehouse, WarehouseType
from apps.materials.entry_units import convert_field, entry_unit_field, to_stock_quantity

from .models import ProductionBatch, QualityParameter, Recipe, RecipeItem

QTY = {"max_digits": 14, "decimal_places": 3}
# Bottles are counted one by one.
BOTTLES = {"max_digits": 14, "decimal_places": 0}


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
    quantity_required_unit = entry_unit_field()

    class Meta:
        model = RecipeItem
        fields = ["raw_material", "quantity_required", "wastage_percent"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("raw_material")
        self.fields["raw_material"].queryset = self.fields["raw_material"].queryset.select_related("unit")
        self.order_fields(["raw_material", "quantity_required", "quantity_required_unit", "wastage_percent"])

    def clean(self):
        cleaned = super().clean()
        material = cleaned.get("raw_material")
        convert_field(self, material, "quantity_required", "quantity_required_unit")
        require_whole_if_counted(self, "quantity_required", material.unit if material else None)
        return cleaned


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
    planned_qty = forms.DecimalField(label="Bottles to make", min_value=Decimal("1"), **BOTTLES)
    supervisor = forms.ModelChoiceField(
        queryset=Employee.objects.filter(employment_status__in=WORKING_STATUSES), required=False
    )
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    plan_anyway = forms.BooleanField(
        label="Plan anyway",
        required=False,
        help_text="Tick this to save the plan even though there is not enough material.",
    )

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
        min_value=Decimal("1"),
        **BOTTLES,
    )
    accepted_qty = forms.DecimalField(
        label="Good bottles (go to inventory)",
        help_text="Leave empty if all the bottles made are good, or if you filled in the bad ones.",
        required=False,
        min_value=Decimal("0"),
        **BOTTLES,
    )
    rejected_qty = forms.DecimalField(
        label="Bad bottles (kept out of inventory)",
        help_text="Leave empty if none are bad, or if you filled in the good ones.",
        required=False,
        min_value=Decimal("0"),
        **BOTTLES,
    )
    shortfall_reason = forms.ChoiceField(
        label="Why fewer?",
        choices=[("", "Choose a reason"), *ProductionBatch.ShortfallReason.choices],
        required=False,
        help_text="Needed only when fewer bottles were made than the plan says.",
    )
    shortfall_note = forms.CharField(label="Note", max_length=255, required=False)
    numbers_confirmed = forms.BooleanField(
        label="These numbers are correct",
        required=False,
        help_text="Tick this to save even though the material used looks unusual.",
    )
    completion_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    # Material used outside this share of the expected amount needs a tick to continue.
    LOW_USE = Decimal("0.9")
    HIGH_USE = Decimal("1.2")

    def __init__(self, *args, batch, parameters, **kwargs):
        super().__init__(*args, **kwargs)
        self.batch = batch
        self.needs_confirmation = False
        self.rows = list(batch.consumptions.select_related("raw_material__unit"))
        self.parameters = list(parameters)
        self.initial.setdefault("actual_qty", int(batch.planned_qty))
        for row in self.rows:
            self.fields[f"used_{row.raw_material_id}"] = forms.DecimalField(
                label=f"{row.raw_material} used", min_value=Decimal("0"), initial=row.planned_qty, **QTY
            )
            self.fields[f"used_unit_{row.raw_material_id}"] = entry_unit_field()
        for parameter in self.parameters:
            self.fields[f"measured_{parameter.pk}"] = forms.DecimalField(
                label=f"{parameter} measured", max_digits=14, decimal_places=4, required=False
            )
            self.fields[f"remarks_{parameter.pk}"] = forms.CharField(
                label=f"{parameter} notes", max_length=255, required=False
            )

    def _fill_good_and_bad(self, cleaned, actual):
        """Fill the box left empty: no Bad means all are good; no Good means the rest are good.

        A box that failed its own check is left alone and reported as it is.
        """
        if actual is None or self.errors.keys() & {"accepted_qty", "rejected_qty"}:
            return
        accepted, rejected = cleaned.get("accepted_qty"), cleaned.get("rejected_qty")
        if accepted is None and rejected is None:
            cleaned["accepted_qty"], cleaned["rejected_qty"] = actual, Decimal("0")
        elif rejected is None:
            if accepted > actual:
                self.add_error("accepted_qty", "Good bottles cannot be more than bottles made.")
            else:
                cleaned["rejected_qty"] = actual - accepted
        elif accepted is None:
            if rejected > actual:
                self.add_error("rejected_qty", "Bad bottles cannot be more than bottles made.")
            else:
                cleaned["accepted_qty"] = actual - rejected

    def clean(self):
        cleaned = super().clean()
        for row in self.rows:
            name = f"used_{row.raw_material_id}"
            if cleaned.get(name) is None:
                continue
            converted, error = to_stock_quantity(
                row.raw_material, cleaned[name], cleaned.get(f"used_unit_{row.raw_material_id}")
            )
            if error:
                self.add_error(name, error)
            else:
                cleaned[name] = converted
        self._fill_good_and_bad(cleaned, cleaned.get("actual_qty"))
        actual, accepted, rejected = (
            cleaned.get(name) for name in ("actual_qty", "accepted_qty", "rejected_qty")
        )
        if None not in (actual, accepted, rejected) and accepted + rejected != actual:
            raise forms.ValidationError("Good bottles plus bad bottles must equal bottles made.")
        if actual is not None:
            self._clean_shortfall(cleaned, actual)
        if actual is not None and not self.errors and not cleaned.get("numbers_confirmed"):
            warnings = self.material_warnings(actual, cleaned)
            if warnings:
                self.needs_confirmation = True
                for warning in warnings:
                    self.add_error(None, warning)
        return cleaned

    def _clean_shortfall(self, cleaned, actual):
        if actual >= self.batch.planned_qty:
            cleaned["shortfall_reason"] = cleaned["shortfall_note"] = ""
            return
        reason = cleaned.get("shortfall_reason")
        if not reason:
            self.add_error("shortfall_reason", "Choose why fewer bottles were made.")
        elif (
            reason == ProductionBatch.ShortfallReason.OTHER and not cleaned.get("shortfall_note", "").strip()
        ):
            self.add_error("shortfall_note", "Write a short note for Other.")

    def material_warnings(self, actual, cleaned) -> list[str]:
        """Warn for each material used far below or above what this many bottles usually need."""
        warnings = []
        for row in self.rows:
            used = cleaned.get(f"used_{row.raw_material_id}")
            if used is None:
                continue
            expected = row.planned_qty * actual / self.batch.planned_qty
            if expected * self.LOW_USE <= used <= expected * self.HIGH_USE:
                continue
            unit = row.raw_material.unit.symbol
            warnings.append(
                f"Check the numbers: {quantity(actual)} bottles usually need about "
                f"{quantity(round_quantity(expected))} {unit} of {row.raw_material}, "
                f"but {quantity(used)} was entered."
            )
        return warnings

    def material_rows(self):
        return [
            {
                "material": row.raw_material,
                "planned": f"{quantity(row.planned_qty)} {row.raw_material.unit.symbol}",
                "field": self[f"used_{row.raw_material_id}"],
                "unit": self[f"used_unit_{row.raw_material_id}"],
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
