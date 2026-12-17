import uuid
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, formset_factory, inlineformset_factory
from django.utils import timezone

from apps.catalog.models import ContainerType, ProductVariant
from apps.core.crud import money, quantity
from apps.core.documents import Table, table_row
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.core.numbers import is_whole
from apps.core.suggestions import suggest_from
from apps.customers.forms import BuyerNameMixin
from apps.customers.models import Customer, CustomerAddress
from apps.customers.services import walk_in
from apps.employees.models import WORKING_STATUSES
from apps.inventory.models import Warehouse, WarehouseType
from apps.payments.models import PaymentMethod

from .models import ReturnCondition, SalesChannel, SalesOrder, SalesOrderItem

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def quantity_field(label: str, *, whole: bool = False) -> forms.DecimalField:
    return forms.DecimalField(
        label=label,
        max_digits=14,
        decimal_places=0 if whole else 3,
        min_value=Decimal("0"),
        required=False,
    )


def not_in_future(value):
    if value > timezone.localdate():
        raise forms.ValidationError("The date cannot be in the future.")
    return value


class AddressChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.customer.name}: {obj}"


# ---- Orders ---------------------------------------------------------------------------------------


class SalesOrderForm(MasterDataForm):
    # Choose one of the customer's saved addresses, or type a new one (it is saved for the customer).
    new_delivery_address = forms.CharField(
        label="Or type a new delivery address",
        max_length=255,
        required=False,
        help_text="For an address that is not in the list. It is saved for this customer.",
    )
    field_order = [
        "customer",
        "salesman",
        "order_date",
        "delivery_address",
        "new_delivery_address",
    ]

    class Meta:
        model = SalesOrder
        fields = ["customer", "salesman", "order_date", "delivery_address", "notes"]
        field_classes = {"delivery_address": AddressChoiceField}
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, can_add_address=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.created_choices = {}
        suggest_from(self.fields["new_delivery_address"], "address-lines")
        self.fields["salesman"].help_text = "Leave empty if no salesman took this order."
        if not can_add_address:
            del self.fields["new_delivery_address"]
        self.limit_to_active("customer")
        self.limit_choices("salesman", Q(employment_status__in=WORKING_STATUSES))
        self.fields["delivery_address"].queryset = CustomerAddress.objects.select_related("customer").filter(
            customer__active=True
        )
        if not self.instance.pk:
            self.initial.setdefault("order_date", timezone.localdate())

    def clean(self):
        cleaned = super().clean()
        typed = " ".join((cleaned.get("new_delivery_address") or "").split())
        if "new_delivery_address" in self.fields:
            cleaned["new_delivery_address"] = typed
        # The channel is not asked: an order with a salesman is a salesman order.
        self.instance.channel = SalesChannel.SALESMAN if cleaned.get("salesman") else SalesChannel.DIRECT
        customer = cleaned.get("customer")
        if typed and cleaned.get("delivery_address"):
            self.add_error(
                "new_delivery_address", "Choose an address from the list or type a new one, not both."
            )
        elif typed and customer is not None:
            same = customer.addresses.filter(address__iexact=typed).first()
            if same is not None:
                cleaned["delivery_address"] = same
        return cleaned

    def save(self, commit=True):
        typed = self.cleaned_data.get("new_delivery_address", "")
        customer = self.cleaned_data.get("customer")
        if commit and typed and customer is not None and not self.cleaned_data.get("delivery_address"):
            made = CustomerAddress.objects.create(customer=customer, label="Delivery", address=typed)
            self.instance.delivery_address = made
            self.created_choices["delivery_address"] = made
        return super().save(commit=commit)


class SalesOrderItemForm(MasterDataForm):
    class Meta:
        model = SalesOrderItem
        fields = ["product_variant", "quantity"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("product_variant")
        field = self.fields["product_variant"]
        field.queryset = field.queryset.select_related("product", "capacity_unit")

    def clean_quantity(self):
        value = self.cleaned_data["quantity"]
        if not is_whole(value):
            raise forms.ValidationError("Enter a whole number: bottles and packs are counted one by one.")
        return value


class BaseOrderItemFormSet(BaseInlineFormSet):
    def kept_forms(self):
        return [
            form
            for form in self.forms
            if (form.instance.pk or form.has_changed()) and not self._should_delete_form(form)
        ]

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        kept = self.kept_forms()
        if not kept:
            raise forms.ValidationError("Add at least one item to the order.")
        variants = [form.cleaned_data.get("product_variant") for form in kept]
        if len(variants) != len(set(variants)):
            raise forms.ValidationError("Each product can appear only once; combine the quantities.")


OrderItemFormSet = inlineformset_factory(
    SalesOrder,
    SalesOrderItem,
    form=SalesOrderItemForm,
    formset=BaseOrderItemFormSet,
    extra=3,
    can_delete=True,
)


# ---- Counter sales --------------------------------------------------------------------------------


class PaymentFieldsMixin:
    """Amount received now, how it was paid, and the cheque or transaction reference."""

    def add_payment_fields(self, label="Amount received now (PKR)"):
        self.fields["amount_received"] = forms.DecimalField(
            label=label, max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
        )
        self.fields["method"] = forms.ChoiceField(
            label="Paid by", choices=PaymentMethod.choices, initial=PaymentMethod.CASH
        )
        self.fields["reference"] = forms.CharField(
            label="Cheque or transaction ID", max_length=60, required=False
        )

    def clean_payment(self, cleaned):
        amount = cleaned.get("amount_received") or Decimal("0")
        if (
            amount > 0
            and cleaned.get("method") != PaymentMethod.CASH
            and not cleaned.get("reference", "").strip()
        ):
            self.add_error("reference", "Enter the cheque number or transaction ID for a non-cash payment.")
        return amount


class EmptiesFieldsMixin:
    """One whole-number input per active container type for empties handed back."""

    def add_empties_fields(self):
        self.container_types = list(ContainerType.objects.filter(active=True))
        for container_type in self.container_types:
            self.fields[f"empties_{container_type.pk}"] = quantity_field(
                f"Empties returned: {container_type.name}", whole=True
            )

    def empties(self) -> list[tuple[ContainerType, int]]:
        return [
            (container_type, int(self.cleaned_data.get(f"empties_{container_type.pk}") or 0))
            for container_type in self.container_types
            if self.cleaned_data.get(f"empties_{container_type.pk}")
        ]


class CounterSaleForm(
    BuyerNameMixin, PaymentFieldsMixin, EmptiesFieldsMixin, AccessibleErrorsMixin, forms.Form
):
    customer = forms.ModelChoiceField(queryset=Customer.objects.filter(active=True))
    warehouse = forms.ModelChoiceField(
        label="Sell from godown",
        queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.MAIN),
    )
    invoice_date = forms.DateField(label="Sale date", widget=DATE_INPUT)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_payment_fields()
        self.add_empties_fields()
        self.initial.setdefault("invoice_date", timezone.localdate())
        default = Warehouse.objects.filter(is_default=True).first()
        if default is not None:
            self.initial.setdefault("warehouse", default.pk)
        self.add_buyer_fields()
        buyer = walk_in()
        if buyer is not None:
            self.initial.setdefault("customer", buyer.pk)
        self.fields["pay"] = forms.ChoiceField(
            label="Payment",
            required=False,
            initial="full",
            choices=[("full", "Paid in full"), ("credit", "On credit (udhaar)"), ("part", "Paid a part")],
        )
        self.fields["amount_received"].label = "Amount received (PKR)"
        self.fields["amount_received"].show_when = "pay:part"

    def clean_invoice_date(self):
        return not_in_future(self.cleaned_data["invoice_date"])

    def clean(self):
        cleaned = super().clean()
        cleaned["amount_received"] = self.clean_payment(cleaned)
        self.clean_buyer(cleaned)
        pay = cleaned.get("pay")
        if pay in ("full", "credit"):
            cleaned["amount_received"] = 0
        needs_reference = pay == "full" and cleaned.get("method") != PaymentMethod.CASH
        if needs_reference and not cleaned.get("reference", "").strip():
            self.add_error("reference", "Enter the cheque number or transaction ID for a non-cash payment.")
        return cleaned


class SaleLineForm(AccessibleErrorsMixin, forms.Form):
    product_variant = forms.ModelChoiceField(
        label="Product",
        queryset=ProductVariant.objects.filter(active=True).select_related("product", "capacity_unit"),
        required=False,
    )
    quantity = forms.DecimalField(max_digits=14, decimal_places=0, min_value=Decimal("1"), required=False)

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get("product_variant")) != bool(cleaned.get("quantity")):
            raise forms.ValidationError("Choose a product and enter its quantity, or leave both empty.")
        return cleaned


class BaseSaleLineFormSet(forms.BaseFormSet):
    def lines(self):
        return [
            (form.cleaned_data["product_variant"], form.cleaned_data["quantity"])
            for form in self.forms
            if form.cleaned_data.get("product_variant")
        ]

    def clean(self):
        if any(self.errors):
            return
        lines = self.lines()
        if not lines:
            raise forms.ValidationError("Add at least one item.")
        variants = [variant for variant, _ in lines]
        if len(variants) != len(set(variants)):
            raise forms.ValidationError("Each product can appear only once; combine the quantities.")


SaleLineFormSet = formset_factory(SaleLineForm, formset=BaseSaleLineFormSet, extra=2)


# ---- Returns --------------------------------------------------------------------------------------


class ReturnForm(AccessibleErrorsMixin, forms.Form):
    """Good and damaged quantities per invoice line, with where each kind goes."""

    return_date = forms.DateField(widget=DATE_INPUT)
    reason = forms.CharField(max_length=255)
    good_location = forms.ModelChoiceField(
        label="Good stock goes to",
        queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.MAIN),
    )
    damaged_location = forms.ModelChoiceField(
        label="Damaged stock goes to",
        queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.DAMAGED),
        required=False,
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, items, eligible, **kwargs):
        super().__init__(*args, **kwargs)
        self.items, self.eligible = items, eligible
        self.initial.setdefault("return_date", timezone.localdate())
        default = Warehouse.objects.filter(is_default=True).first()
        if default is not None:
            self.initial.setdefault("good_location", default.pk)
        for item in items:
            self.fields[f"good_{item.pk}"] = quantity_field(f"Good {item.description}", whole=True)
            self.fields[f"damaged_{item.pk}"] = quantity_field(f"Damaged {item.description}", whole=True)

    def clean_return_date(self):
        return not_in_future(self.cleaned_data["return_date"])

    def clean(self):
        cleaned = super().clean()
        damaged = any(cleaned.get(f"damaged_{item.pk}") for item in self.items)
        if damaged and not cleaned.get("damaged_location"):
            self.add_error("damaged_location", "Choose where the damaged stock goes.")
        return cleaned

    def header_fields(self):
        return [self["return_date"], self["reason"], self["good_location"], self["damaged_location"]]

    def tables(self):
        rows = [
            table_row(
                item.description,
                [quantity(item.quantity), quantity(self.eligible[item.pk]), money(item.unit_price)],
                [self[f"good_{item.pk}"], self[f"damaged_{item.pk}"]],
            )
            for item in self.items
        ]
        return [
            Table(
                "Quantities returned",
                ["Product", "Invoiced", "Can return", "Unit price", "Good", "Damaged"],
                rows,
                empty="Everything on this invoice has already been returned.",
                hint="Returned goods come back at the cost they left at. The credit is applied to this "
                "invoice first, "
                "then to the customer's oldest unpaid bills; the rest stays as customer credit.",
            )
        ]

    def quantities(self):
        for item in self.items:
            for condition, prefix in ((ReturnCondition.GOOD, "good"), (ReturnCondition.DAMAGED, "damaged")):
                value = self.cleaned_data.get(f"{prefix}_{item.pk}")
                if value:
                    yield item, value, condition
