import uuid
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from apps.catalog.forms import require_whole_if_counted
from apps.core.crud import quantity
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.inventory.models import Warehouse, WarehouseType
from apps.materials.entry_units import convert_field, entry_unit_field, to_stock_quantity

from .models import PurchaseOrder, PurchaseOrderItem


class PurchaseOrderForm(MasterDataForm):
    class Meta:
        model = PurchaseOrder
        fields = ["supplier", "warehouse", "order_date", "expected_date", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}
        labels = {
            "warehouse": "Deliver to godown",
            "expected_date": "Expected delivery date",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("supplier")
        self.limit_choices("warehouse", Q(active=True, warehouse_type=WarehouseType.MAIN))
        if not self.instance.pk:
            self.initial.setdefault("order_date", timezone.localdate())
            default = Warehouse.objects.filter(is_default=True).first()
            if default is not None:
                self.initial.setdefault("warehouse", default.pk)


class PurchaseItemForm(MasterDataForm):
    ordered_qty_unit = entry_unit_field()

    class Meta:
        model = PurchaseOrderItem
        fields = ["raw_material", "ordered_qty", "unit_price", "discount", "tax"]
        labels = {
            "raw_material": "Material",
            "ordered_qty": "Quantity",
            "unit_price": "Price per unit (PKR)",
            "discount": "Discount (PKR)",
            "tax": "Tax (PKR)",
        }
        help_texts = {
            "unit_price": "The price of one piece (or one stock unit), even if the quantity is typed in kg.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("raw_material")
        self.fields["raw_material"].queryset = self.fields["raw_material"].queryset.select_related("unit")
        self.order_fields(["raw_material", "ordered_qty", "ordered_qty_unit"])

    def clean(self):
        cleaned = super().clean()
        material = cleaned.get("raw_material")
        convert_field(self, material, "ordered_qty", "ordered_qty_unit")
        require_whole_if_counted(self, "ordered_qty", material.unit if material else None)
        return cleaned


class BasePurchaseItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        kept = [
            form
            for form in self.forms
            if (form.instance.pk or form.has_changed()) and not self._should_delete_form(form)
        ]
        if not kept:
            raise forms.ValidationError("Add at least one item to the purchase order.")
        materials = [form.cleaned_data.get("raw_material") for form in kept]
        if len(materials) != len(set(materials)):
            raise forms.ValidationError("Each material can appear only once; combine the quantities.")


PurchaseItemFormSet = inlineformset_factory(
    PurchaseOrder,
    PurchaseOrderItem,
    form=PurchaseItemForm,
    formset=BasePurchaseItemFormSet,
    extra=3,
    can_delete=True,
)


class ReceiptForm(AccessibleErrorsMixin, forms.Form):
    """Header of a goods receipt plus accepted/rejected inputs for each outstanding order line."""

    warehouse = forms.ModelChoiceField(
        label="Godown", queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.MAIN)
    )
    received_date = forms.DateField(
        label="Date received", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    notes = forms.CharField(
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the supplier's delivery note number.",
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, items, **kwargs):
        super().__init__(*args, **kwargs)
        self.items = items
        for item in items:
            self.fields[f"unit_{item.pk}"] = entry_unit_field()
            for kind, label, help_text in (
                ("accepted", "good quantity", "Goes into stock."),
                ("rejected", "rejected quantity", "Not taken into stock; stays on the order."),
            ):
                self.fields[f"{kind}_{item.pk}"] = forms.DecimalField(
                    label=f"{item.raw_material.name}: {label}",
                    help_text=help_text,
                    max_digits=14,
                    decimal_places=3,
                    min_value=Decimal("0"),
                    required=False,
                    # Usually everything ordered has come, so only a shortfall has to be typed.
                    initial=quantity(item.outstanding_qty).replace(",", "") if kind == "accepted" else None,
                )

    def clean(self):
        cleaned = super().clean()
        for item in self.items:
            for kind in ("accepted", "rejected"):
                name = f"{kind}_{item.pk}"
                if cleaned.get(name) is None:
                    continue
                converted, error = to_stock_quantity(
                    item.raw_material, cleaned[name], cleaned.get(f"unit_{item.pk}")
                )
                if error:
                    self.add_error(name, error)
                else:
                    cleaned[name] = converted
        if self.errors:
            return cleaned
        for item in self.items:
            accepted = cleaned.get(f"accepted_{item.pk}") or Decimal("0")
            rejected = cleaned.get(f"rejected_{item.pk}") or Decimal("0")
            # With the good quantity filled in for them, someone may type the rejected one and stop there.
            if rejected and accepted + rejected > item.outstanding_qty:
                self.add_error(
                    f"accepted_{item.pk}",
                    "Good and rejected together are more than was ordered. Lower the good quantity.",
                )
        return cleaned

    def clean_received_date(self):
        value = self.cleaned_data["received_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The receipt date cannot be in the future.")
        return value

    def line_rows(self):
        """Bound fields per order line, for the template."""
        return [
            {
                "item": item,
                "ordered": f"{quantity(item.ordered_qty)} {item.raw_material.unit.symbol}",
                "outstanding": quantity(item.outstanding_qty),
                "accepted": self[f"accepted_{item.pk}"],
                "rejected": self[f"rejected_{item.pk}"],
                "unit": self[f"unit_{item.pk}"],
            }
            for item in self.items
        ]

    def quantities(self):
        for item in self.items:
            accepted = self.cleaned_data.get(f"accepted_{item.pk}") or Decimal("0")
            rejected = self.cleaned_data.get(f"rejected_{item.pk}") or Decimal("0")
            yield item, accepted, rejected
