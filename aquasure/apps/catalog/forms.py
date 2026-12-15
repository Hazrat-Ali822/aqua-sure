from datetime import timedelta
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from apps.core.forms import MasterDataForm, NewChoice, NewChoiceMixin, OpenListMixin

from .models import (
    PACKAGING_TYPES,
    ContainerType,
    Product,
    ProductCategory,
    ProductPrice,
    ProductVariant,
    Unit,
    UnitConversion,
)


def require_whole_if_counted(form, field_name: str, unit) -> None:
    """A quantity may have only as many decimals as its unit allows: none for pieces (caps, labels)."""
    value = form.cleaned_data.get(field_name)
    if unit is None or value is None:
        return
    places = unit.decimal_places
    if value != value.quantize(Decimal(1).scaleb(-places)):
        if places == 0:
            form.add_error(field_name, f"This is counted in {unit}; enter a whole number.")
        else:
            form.add_error(field_name, f"Use at most {places} decimal places for {unit}.")


class UnitForm(MasterDataForm):
    class Meta:
        model = Unit
        fields = ["name", "symbol", "unit_type", "decimal_places", "active"]


class UnitConversionForm(MasterDataForm):
    class Meta:
        model = UnitConversion
        fields = ["from_unit", "to_unit", "factor"]
        help_texts = {"factor": "How many 'to' units make one 'from' unit, for example 1 L = 1000 ml."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("from_unit", "to_unit")


class ContainerTypeForm(MasterDataForm):
    class Meta:
        model = ContainerType
        fields = ["code", "name", "active"]


class ProductCategoryForm(MasterDataForm):
    class Meta:
        model = ProductCategory
        fields = ["name", "parent", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("parent")
        if self.instance.pk:
            self.fields["parent"].queryset = self.fields["parent"].queryset.exclude(pk=self.instance.pk)


class ProductForm(NewChoiceMixin, MasterDataForm):
    new_choices = (NewChoice("category", ProductCategory, "category"),)

    class Meta:
        model = Product
        fields = ["product_code", "name", "category", "description", "active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("category")


class VariantForm(OpenListMixin, MasterDataForm):
    open_lists = {"packaging_type": ("packaging-types", PACKAGING_TYPES)}

    class Meta:
        model = ProductVariant
        fields = [
            "sku",
            "barcode",
            "capacity_value",
            "capacity_unit",
            "packaging_type",
            "min_stock",
            "is_returnable",
            "container_type",
            "active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("capacity_unit", "container_type")

    def clean_barcode(self):
        # Store "no barcode" as NULL so the unique constraint allows many variants without one.
        return self.cleaned_data.get("barcode") or None


class BaseVariantFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        has_variant = any(
            form.instance.pk or (form.has_changed() and form.cleaned_data) for form in self.forms
        )
        if not has_variant:
            raise forms.ValidationError("Add at least one size (variant) for the product.")


VariantFormSet = inlineformset_factory(
    Product, ProductVariant, form=VariantForm, formset=BaseVariantFormSet, extra=1, can_delete=False
)


class ProductPriceForm(MasterDataForm):
    """Prices that have already taken effect are history: only their end date may change."""

    LOCKED_FIELDS = ("product_variant", "price_type", "customer", "unit_price", "effective_from")

    class Meta:
        model = ProductPrice
        fields = ["product_variant", "price_type", "customer", "unit_price", "effective_from", "effective_to"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product_variant"].queryset = ProductVariant.objects.select_related(
            "product", "capacity_unit"
        )
        self.limit_choices("product_variant", Q(active=True, product__active=True))
        self.limit_to_active("customer")
        self.locked = bool(self.instance.pk and self.instance.effective_from <= timezone.localdate())
        if self.locked:
            for name in self.LOCKED_FIELDS:
                self.fields[name].disabled = True
            self.note = (
                "This price has already taken effect, so only its end date can change. "
                "To change the amount, end this price and add a new one."
            )

    def clean_effective_to(self):
        effective_to = self.cleaned_data.get("effective_to")
        if self.locked and effective_to is not None:
            earliest = timezone.localdate() - timedelta(days=1)
            if effective_to < earliest:
                raise forms.ValidationError(
                    "A price that has taken effect can be ended yesterday at the earliest, not further back."
                )
        return effective_to
