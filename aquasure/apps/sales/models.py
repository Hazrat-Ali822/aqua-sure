"""Sales orders, invoices and returns (SRS 5.6, ERD 4.7, workflow 6.3).

Prices come from the price list and are copied onto every line, so later price changes never
alter a document (FR-010). Manual discounts and sales tax are not offered yet: discount
authority and the tax treatment are owner and accountant decisions (SRS section 11, BR-010).

An invoice is posted when the goods are handed over (at the counter or at a route drop), so its
quantities leave stock when it is posted and each line keeps the cost they left at (FR-033).
"""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.fields import MONEY, QUANTITY, UNIT_COST
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO, round_money

POSITIVE_QUANTITY = [MinValueValidator(Decimal("0.001"))]


class SalesChannel(models.TextChoices):
    DIRECT = "direct", "Direct"
    SALESMAN = "salesman", "Salesman route"


class OrderStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    CONFIRMED = "confirmed", "Confirmed"
    PARTIALLY_DELIVERED = "partially_delivered", "Partially delivered"
    DELIVERED = "delivered", "Delivered"
    CANCELLED = "cancelled", "Cancelled"


OPEN_ORDER_STATUSES = (OrderStatus.CONFIRMED, OrderStatus.PARTIALLY_DELIVERED)


class SalesOrder(TimeStampedModel):
    """A pre-booked customer order (FR-032). It is fulfilled by route drops, possibly over several trips."""

    order_number = models.CharField(max_length=20, unique=True, editable=False)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="sales_orders")
    channel = models.CharField(max_length=20, choices=SalesChannel.choices, default=SalesChannel.DIRECT)
    salesman = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Required for salesman orders; optional for direct orders.",
    )
    order_date = models.DateField()
    delivery_address = models.ForeignKey(
        "customers.CustomerAddress", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.DRAFT)
    total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    notes = models.TextField(max_length=1000, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    confirmed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-order_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=OrderStatus.values), name="sales_order_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(channel__in=SalesChannel.values), name="sales_order_channel_valid"
            ),
            models.CheckConstraint(
                condition=Q(channel=SalesChannel.DIRECT) | Q(salesman__isnull=False),
                name="sales_order_salesman_channel_has_salesman",
            ),
            models.CheckConstraint(
                condition=Q(status__in=[OrderStatus.DRAFT, OrderStatus.CANCELLED])
                | Q(confirmed_by__isnull=False, confirmed_at__isnull=False),
                name="sales_order_confirmed_has_confirmer",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.order_number} ({self.customer.name})"

    @property
    def is_editable(self) -> bool:
        """A draft, or a confirmed order that is not on any load yet, can still be changed."""
        if self.status == OrderStatus.DRAFT:
            return True
        return (
            self.status == OrderStatus.CONFIRMED and not self.deliveries.exclude(status="cancelled").exists()
        )

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_ORDER_STATUSES

    def clean(self):
        errors = {}
        if self.channel == SalesChannel.SALESMAN and not self.salesman_id:
            errors["salesman"] = "Choose the salesman for a salesman order."
        other_customers_address = (
            self.delivery_address_id
            and self.customer_id
            and self.delivery_address.customer_id != self.customer_id
        )
        if other_customers_address:
            errors["delivery_address"] = "Choose one of this customer's addresses."
        if errors:
            raise ValidationError(errors)

    def recalculate_total(self) -> None:
        self.total = round_money(sum((item.line_total for item in self.items.all()), ZERO))


class SalesOrderItem(models.Model):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="items")
    product_variant = models.ForeignKey("catalog.ProductVariant", on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QUANTITY, validators=POSITIVE_QUANTITY)
    # Copied from the price list in effect on the order date when the order is saved.
    unit_price = models.DecimalField(**MONEY, default=ZERO, editable=False)
    line_total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    # Running total of invoiced (delivered) quantities, changed only while the order row is locked.
    delivered_qty = models.DecimalField(**QUANTITY, default=ZERO, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_order_item_qty_positive"),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0, line_total__gte=0),
                name="sales_order_item_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(delivered_qty__gte=0, delivered_qty__lte=F("quantity")),
                name="sales_order_item_delivered_within_order",
            ),
            models.UniqueConstraint(
                fields=["order", "product_variant"], name="sales_order_item_unique_variant"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_variant} x {self.quantity}"

    @property
    def outstanding_qty(self) -> Decimal:
        return self.quantity - self.delivered_qty


class SalesInvoice(TimeStampedModel):
    """A posted sales invoice. Amounts never change after posting; only ``settled_amount`` grows
    as payments and return credits are allocated to it (FR-034, FR-035)."""

    invoice_number = models.CharField(max_length=20, unique=True, editable=False)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="invoices")
    order = models.ForeignKey(
        SalesOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices"
    )
    channel = models.CharField(max_length=20, choices=SalesChannel.choices)
    salesman = models.ForeignKey(
        "employees.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The stock location the goods left from.",
    )
    invoice_date = models.DateField()
    due_date = models.DateField()
    total = models.DecimalField(**MONEY)
    # Cost of the goods at the moment they left stock, for gross-profit reporting.
    cost_total = models.DecimalField(**MONEY)
    settled_amount = models.DecimalField(**MONEY, default=ZERO)
    notes = models.TextField(max_length=1000, blank=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    # Set for counter sales so a double submission posts once; route invoices use the drop's key.
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-invoice_date", "-id"]
        default_permissions = ("view", "add")
        indexes = [models.Index(fields=["customer", "due_date"], name="sales_invoice_customer_due_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(channel__in=SalesChannel.values), name="sales_invoice_channel_valid"
            ),
            models.CheckConstraint(
                condition=Q(total__gte=0, cost_total__gte=0, settled_amount__gte=0)
                & Q(settled_amount__lte=F("total")),
                name="sales_invoice_settled_within_total",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=F("invoice_date")), name="sales_invoice_due_after_invoice"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.invoice_number} ({self.customer.name})"

    @property
    def balance_due(self) -> Decimal:
        return self.total - self.settled_amount

    @property
    def payment_status(self) -> str:
        if self.settled_amount >= self.total:
            return "Paid"
        if self.settled_amount > 0:
            return "Partly paid"
        return "Unpaid"

    def is_overdue(self, today: date | None = None) -> bool:
        return self.balance_due > 0 and self.due_date < (today or timezone.localdate())


class SalesInvoiceItem(ImmutableModel):
    invoice = models.ForeignKey(SalesInvoice, on_delete=models.PROTECT, related_name="items")
    order_item = models.ForeignKey(
        SalesOrderItem, null=True, blank=True, on_delete=models.PROTECT, related_name="invoice_items"
    )
    product_variant = models.ForeignKey("catalog.ProductVariant", on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(**QUANTITY)
    unit_price = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY)
    unit_cost = models.DecimalField(**UNIT_COST)
    cost_total = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    quantity__gt=0, unit_price__gte=0, line_total__gte=0, unit_cost__gte=0, cost_total__gte=0
                ),
                name="sales_invoice_item_values",
            )
        ]

    def __str__(self) -> str:
        return f"{self.description} x {self.quantity}"


class ReturnCondition(models.TextChoices):
    GOOD = "good", "Good (back to stock)"
    DAMAGED = "damaged", "Damaged"


class SalesReturn(TimeStampedModel):
    """Goods returned against a posted invoice (FR-036). The credit is applied to the invoice first;
    any remainder stays as customer credit to apply to other invoices."""

    return_number = models.CharField(max_length=20, unique=True, editable=False)
    invoice = models.ForeignKey(SalesInvoice, on_delete=models.PROTECT, related_name="returns")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    return_date = models.DateField()
    reason = models.CharField(max_length=255)
    credit_amount = models.DecimalField(**MONEY)
    allocated_amount = models.DecimalField(**MONEY, default=ZERO)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    submission_key = models.UUIDField(unique=True, editable=False)

    class Meta:
        ordering = ["-return_date", "-id"]
        default_permissions = ("view", "add")
        constraints = [
            models.CheckConstraint(
                condition=Q(credit_amount__gt=0, allocated_amount__gte=0)
                & Q(allocated_amount__lte=F("credit_amount")),
                name="sales_return_allocated_within_credit",
            )
        ]

    def __str__(self) -> str:
        return f"{self.return_number} ({self.customer.name})"

    @property
    def unapplied_amount(self) -> Decimal:
        return self.credit_amount - self.allocated_amount


class SalesReturnItem(ImmutableModel):
    sales_return = models.ForeignKey(SalesReturn, on_delete=models.PROTECT, related_name="items")
    invoice_item = models.ForeignKey(SalesInvoiceItem, on_delete=models.PROTECT, related_name="return_items")
    quantity = models.DecimalField(**QUANTITY)
    condition = models.CharField(max_length=20, choices=ReturnCondition.choices)
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, related_name="+")
    # The cost the goods left stock at; returned goods come back at the same cost.
    unit_cost = models.DecimalField(**UNIT_COST)
    cost_amount = models.DecimalField(**MONEY)
    credit_amount = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0, unit_cost__gte=0, cost_amount__gte=0, credit_amount__gte=0),
                name="sales_return_item_values",
            ),
            models.CheckConstraint(
                condition=Q(condition__in=ReturnCondition.values), name="sales_return_item_condition_valid"
            ),
        ]
