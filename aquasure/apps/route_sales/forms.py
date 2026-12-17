import uuid
from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import ContainerType
from apps.core.crud import money, quantity
from apps.core.documents import Table, table_row
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.customers.forms import BuyerNameMixin
from apps.customers.models import Customer
from apps.employees.models import WORKING_STATUSES
from apps.inventory.models import Warehouse, WarehouseType
from apps.sales.forms import PaymentFieldsMixin, quantity_field
from apps.sales.models import OPEN_ORDER_STATUSES, SalesOrder

from .models import LOADING_STATUSES, DropStatus, SalesmanLoad


class LoadForm(MasterDataForm):
    class Meta:
        model = SalesmanLoad
        fields = [
            "load_date",
            "salesman",
            "driver",
            "vehicle_location",
            "source_warehouse",
            "route_area",
            "remarks",
        ]
        labels = {
            "load_date": "Date",
            "vehicle_location": "Vehicle",
            "source_warehouse": "From godown",
            "route_area": "Area",
            "remarks": "Notes",
        }
        widgets = {"remarks": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        working = Q(employment_status__in=WORKING_STATUSES)
        self.limit_choices("salesman", working)
        self.limit_choices("driver", working)
        self.limit_choices("vehicle_location", Q(active=True, warehouse_type=WarehouseType.VEHICLE))
        self.limit_choices("source_warehouse", Q(active=True, warehouse_type=WarehouseType.MAIN))
        if not self.instance.pk:
            self.initial.setdefault("load_date", timezone.localdate())
            default = Warehouse.objects.filter(is_default=True).first()
            if default is not None:
                self.initial.setdefault("source_warehouse", default.pk)


class IssueStockForm(AccessibleErrorsMixin, forms.Form):
    """Quantity to issue now for each product with stock at the source or already on the load."""

    def __init__(self, *args, rows, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = rows  # (variant, available at source, already loaded)
        for variant, _, _ in rows:
            self.fields[f"qty_{variant.pk}"] = quantity_field(f"Issue {variant}", whole=True)

    def header_fields(self):
        return []

    def tables(self):
        return [
            Table(
                "Products",
                ["Product", "Available at source", "Already loaded", "Issue now"],
                [
                    table_row(
                        str(variant), [quantity(available), quantity(loaded)], [self[f"qty_{variant.pk}"]]
                    )
                    for variant, available, loaded in self.rows
                ],
                empty="No finished stock is available at the source warehouse.",
                hint="Stock moves to the vehicle's stock location and stays company stock until "
                "it is delivered.",
            )
        ]

    def lines(self):
        return [
            (variant, self.cleaned_data[f"qty_{variant.pk}"])
            for variant, _, _ in self.rows
            if self.cleaned_data.get(f"qty_{variant.pk}")
        ]


class PlanOrderForm(AccessibleErrorsMixin, forms.Form):
    order = forms.ModelChoiceField(
        label="Pre-booked order",
        queryset=SalesOrder.objects.filter(status__in=OPEN_ORDER_STATUSES, customer__active=True)
        .exclude(deliveries__status=DropStatus.PLANNED)
        .select_related("customer"),
    )


class LoadChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        area = f", {obj.route_area}" if obj.route_area else ""
        return f"{obj.load_number}: {obj.salesman.full_name}, {obj.load_date:%d %b %Y}{area}"


class PutOnLoadForm(AccessibleErrorsMixin, forms.Form):
    """Pick the salesman load that will deliver one order."""

    load = LoadChoiceField(label="Salesman load", queryset=SalesmanLoad.objects.none())

    def __init__(self, *args, loads, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["load"]
        field.queryset = loads.filter(status__in=LOADING_STATUSES).select_related("salesman")
        field.empty_label = "Choose a load"
        only = field.queryset[:2]
        if len(only) == 1:
            self.initial.setdefault("load", only[0].pk)


class DropForm(BuyerNameMixin, PaymentFieldsMixin, AccessibleErrorsMixin, forms.Form):
    """One customer visit: goods, empties collected, payment and proof of delivery."""

    receiver_name = forms.CharField(label="Received by", max_length=120, required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, product_rows, planned, **kwargs):
        super().__init__(*args, **kwargs)
        self.planned = planned
        self.product_rows = product_rows  # (key, variant, order_item or None, info cells)
        if not planned:
            self.fields = {
                "customer": forms.ModelChoiceField(queryset=Customer.objects.filter(active=True)),
                **self.fields,
            }
            self.add_buyer_fields()
        self.add_payment_fields(label="Payment collected (PKR)")
        for key, variant, _, _ in product_rows:
            self.fields[f"delivered_{key}"] = quantity_field(f"Delivered {variant}", whole=True)
            if planned:
                self.fields[f"returned_{key}"] = quantity_field(f"Refused at the door {variant}", whole=True)
                self.fields[f"undelivered_{key}"] = quantity_field(f"Not delivered {variant}", whole=True)
        self.container_types = list(ContainerType.objects.filter(active=True))
        for container_type in self.container_types:
            self.fields[f"empties_{container_type.pk}"] = quantity_field(
                f"Empties collected: {container_type.name}", whole=True
            )

    QUANTITY_PREFIXES = ("delivered_", "returned_", "undelivered_", "empties_")

    def clean(self):
        cleaned = super().clean()
        cleaned["amount_received"] = self.clean_payment(cleaned)
        if not self.planned:
            self.clean_buyer(cleaned)
        self.refuse_quantities_without_a_field()
        return cleaned

    def refuse_quantities_without_a_field(self):
        """A quantity for something this page does not list is an error, not something to ignore.

        The list is rebuilt from the vehicle's stock (or the order's open lines) each time. A form kept
        on a phone may name a product that an earlier delivery has since emptied; without this check that
        quantity would be left out and the delivery would still be saved.
        """
        for name, value in self.data.items():
            if name.startswith(self.QUANTITY_PREFIXES) and name not in self.fields and _is_not_zero(value):
                self.add_error(
                    None,
                    "A quantity was entered for something that is no longer on this vehicle or order. "
                    "Open the page again and enter the delivery from the start.",
                )
                return

    def header_fields(self):
        names = ["customer", "new_name", "new_phone"] if not self.planned else []
        names += ["receiver_name", "amount_received", "method", "reference", "notes"]
        return [self[name] for name in names]

    def tables(self):
        if self.planned:
            headers = [
                "Product",
                "Ordered",
                "Still to deliver",
                "On vehicle",
                "Delivered",
                "Refused at door",
                "Not delivered",
            ]
            inputs = ("delivered", "returned", "undelivered")
        else:
            headers = ["Product", "On vehicle", "Delivered"]
            inputs = ("delivered",)
        products = Table(
            "Goods",
            headers,
            [
                table_row(str(variant), cells, [self[f"{name}_{key}"] for name in inputs])
                for key, variant, _, cells in self.product_rows
            ],
            empty="Nothing is left on the vehicle.",
            hint="Goods refused or not delivered stay on the vehicle. Full returnable containers given are "
            "counted from the goods delivered.",
        )
        empties = Table(
            "Empties collected",
            ["Container", "Collected"],
            [table_row(ct.name, [], [self[f"empties_{ct.pk}"]]) for ct in self.container_types],
            empty="No container types are set up.",
        )
        return [products, empties]

    def lines(self):
        for key, variant, order_item, _ in self.product_rows:
            values = [
                self.cleaned_data.get(f"{name}_{key}") or Decimal("0")
                for name in ("delivered", "returned", "undelivered")
            ]
            if any(values):
                yield variant, order_item, values

    def empties(self):
        return [
            (ct, int(self.cleaned_data.get(f"empties_{ct.pk}") or 0))
            for ct in self.container_types
            if self.cleaned_data.get(f"empties_{ct.pk}")
        ]


def _is_not_zero(value) -> bool:
    text = str(value).strip()
    if not text:
        return False
    try:
        return Decimal(text) != 0
    except InvalidOperation:
        return True


class CheckInForm(AccessibleErrorsMixin, forms.Form):
    """The storekeeper's count of what came back (FR-075)."""

    damaged_location = forms.ModelChoiceField(
        label="Damaged stock goes to",
        queryset=Warehouse.objects.filter(active=True, warehouse_type=WarehouseType.DAMAGED),
        required=False,
    )
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    COUNT_FIELDS = ("returned", "damaged", "short")

    def __init__(self, *args, items, containers, **kwargs):
        super().__init__(*args, **kwargs)
        self.items, self.containers = items, containers
        labels = {"returned": "Returned good", "damaged": "Damaged", "short": "Short"}
        for item in items:
            for name in self.COUNT_FIELDS:
                self.fields[f"{name}_{item.pk}"] = quantity_field(
                    f"{labels[name]} {item.product_variant}", whole=True
                )
        container_labels = {
            "returned": "Empties handed in",
            "damaged": "Damaged empties",
            "short": "Short empties",
        }
        for type_id, entry in containers.items():
            for name in self.COUNT_FIELDS:
                self.fields[f"c{name}_{type_id}"] = quantity_field(
                    f"{container_labels[name]} {entry['container_type'].name}", whole=True
                )

    def header_fields(self):
        return [self["damaged_location"], self["notes"]]

    def tables(self):
        stock = Table(
            "Stock",
            ["Product", "Loaded", "Sold", "Left on vehicle", "Returned good", "Damaged", "Short"],
            [
                table_row(
                    str(item.product_variant),
                    [
                        quantity(item.loaded_qty),
                        quantity(item.sold_qty),
                        quantity(item.loaded_qty - item.sold_qty),
                    ],
                    [self[f"{name}_{item.pk}"] for name in self.COUNT_FIELDS],
                )
                for item in self.items
            ],
            hint="For each product, returned good + damaged + short must equal what is left on the vehicle.",
        )
        empties = Table(
            "Empty containers",
            ["Container", "Full given", "Empties collected", "Handed in", "Damaged", "Short"],
            [
                table_row(
                    entry["container_type"].name,
                    [str(entry["issued"]), str(entry["collected"])],
                    [self[f"c{name}_{type_id}"] for name in self.COUNT_FIELDS],
                )
                for type_id, entry in self.containers.items()
            ],
            empty="No empties were collected on this load.",
            hint="Handed in + damaged + short must equal the empties collected on the deliveries.",
        )
        return [stock, empties]

    def counts(self):
        return {
            item.pk: [
                self.cleaned_data.get(f"{name}_{item.pk}") or Decimal("0") for name in self.COUNT_FIELDS
            ]
            for item in self.items
        }

    def container_counts(self):
        return {
            type_id: [int(self.cleaned_data.get(f"c{name}_{type_id}") or 0) for name in self.COUNT_FIELDS]
            for type_id in self.containers
        }


class EndOfDayForm(CheckInForm):
    """Check-in and cash together, for someone who may do both."""

    cash_handed_over = forms.DecimalField(
        label="Cash handed over (PKR)", max_digits=14, decimal_places=2, min_value=Decimal("0")
    )

    def header_fields(self):
        return [self["cash_handed_over"], *super().header_fields()]


class SettleCashForm(AccessibleErrorsMixin, forms.Form):
    cash_handed_over = forms.DecimalField(
        label="Cash handed over (PKR)", max_digits=14, decimal_places=2, min_value=Decimal("0")
    )
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, cash, non_cash, expenses, **kwargs):
        super().__init__(*args, **kwargs)
        self.cash, self.non_cash, self.expenses = cash, non_cash, expenses

    def header_fields(self):
        return [self["cash_handed_over"], self["notes"]]

    def tables(self):
        return [
            Table(
                "Collected on this load",
                ["Kind", "Amount"],
                [
                    table_row("Cash collected", [money(self.cash)]),
                    table_row("Less approved route expenses paid from it", [money(self.expenses)]),
                    table_row("Cash expected in hand", [money(self.cash - self.expenses)]),
                    table_row("Bank transfer, wallet and cheque (verify separately)", [money(self.non_cash)]),
                ],
                hint="A shortfall is recorded as a cash shortage against the salesman.",
            )
        ]
