"""Purchase orders and goods receipts (SRS FR-012 to FR-014, ERD 4.4, workflow 6.1).

Amounts are PKR with two decimals and are always recalculated on the server. Tax is recorded
per line but kept out of stock cost until the accountant approves the tax treatment (BR-010).
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from apps.core.fields import MONEY, NON_NEGATIVE, QUANTITY, UNIT_COST
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO, round_cost, round_money

POSITIVE_QUANTITY = [MinValueValidator(Decimal("0.001"))]


class PurchaseStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    PARTIALLY_RECEIVED = "partially_received", "Partially received"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"
    CLOSED = "closed", "Closed"  # part arrived, and the rest is not coming


RECEIVABLE_STATUSES = (PurchaseStatus.APPROVED, PurchaseStatus.PARTIALLY_RECEIVED)


class PurchaseOrder(TimeStampedModel):
    purchase_number = models.CharField(max_length=20, unique=True, editable=False)
    supplier = models.ForeignKey(
        "suppliers.Supplier", on_delete=models.PROTECT, related_name="purchase_orders"
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
        help_text="Where the goods will be received.",
    )
    order_date = models.DateField()
    expected_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=PurchaseStatus.choices, default=PurchaseStatus.DRAFT)
    subtotal = models.DecimalField(**MONEY, default=ZERO, editable=False)
    discount_total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    tax_total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    notes = models.TextField(max_length=1000, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)
    close_reason = models.CharField(max_length=500, blank=True, editable=False)

    class Meta:
        ordering = ["-order_date", "-id"]
        permissions = [("approve_purchaseorder", "Can approve purchase orders")]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=PurchaseStatus.values), name="purchases_po_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(expected_date__isnull=True) | Q(expected_date__gte=F("order_date")),
                name="purchases_po_expected_after_order",
            ),
            models.CheckConstraint(
                condition=Q(status=PurchaseStatus.DRAFT)
                | Q(status=PurchaseStatus.CANCELLED)
                | Q(approved_by__isnull=False, approved_at__isnull=False),
                name="purchases_po_approved_has_approver",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.purchase_number} ({self.supplier.name})"

    @property
    def is_editable(self) -> bool:
        return self.status == PurchaseStatus.DRAFT

    def clean(self):
        if self.order_date and self.expected_date and self.expected_date < self.order_date:
            raise ValidationError({"expected_date": "The expected date cannot be before the order date."})

    def recalculate_totals(self) -> None:
        items = list(self.items.all())
        self.subtotal = round_money(sum((item.gross_amount for item in items), ZERO))
        self.discount_total = round_money(sum((item.discount for item in items), ZERO))
        self.tax_total = round_money(sum((item.tax for item in items), ZERO))
        self.total = round_money(sum((item.line_total for item in items), ZERO))


class PurchaseOrderItem(models.Model):
    purchase = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    raw_material = models.ForeignKey("materials.RawMaterial", on_delete=models.PROTECT, related_name="+")
    ordered_qty = models.DecimalField("quantity", **QUANTITY, validators=POSITIVE_QUANTITY)
    unit_price = models.DecimalField(**UNIT_COST, validators=NON_NEGATIVE)
    discount = models.DecimalField("discount (PKR)", **MONEY, default=ZERO, validators=NON_NEGATIVE)
    tax = models.DecimalField("tax (PKR)", **MONEY, default=ZERO, validators=NON_NEGATIVE)
    line_total = models.DecimalField(**MONEY, default=ZERO, editable=False)
    # Running totals of posted receipts, updated only while the purchase order row is locked.
    accepted_qty = models.DecimalField(**QUANTITY, default=ZERO, editable=False)
    rejected_qty = models.DecimalField(**QUANTITY, default=ZERO, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(ordered_qty__gt=0), name="purchases_item_qty_positive"),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0, discount__gte=0, tax__gte=0, line_total__gte=0),
                name="purchases_item_amounts_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(accepted_qty__gte=0, rejected_qty__gte=0, accepted_qty__lte=F("ordered_qty")),
                name="purchases_item_accepted_within_order",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.raw_material} x {self.ordered_qty}"

    @property
    def gross_amount(self) -> Decimal:
        return round_money(self.ordered_qty * self.unit_price)

    @property
    def outstanding_qty(self) -> Decimal:
        """Rejected goods do not fulfil the order; the supplier may replace them."""
        return self.ordered_qty - self.accepted_qty

    @property
    def net_unit_cost(self) -> Decimal:
        """Stock cost per unit: price less the line discount spread over the quantity, excluding tax."""
        return round_cost((self.gross_amount - self.discount) / self.ordered_qty)

    def calculate(self) -> None:
        self.line_total = round_money(self.gross_amount - self.discount + self.tax)

    def clean(self):
        complete = self.ordered_qty and self.unit_price is not None and self.discount
        if complete and self.discount > round_money(self.ordered_qty * self.unit_price):
            raise ValidationError({"discount": "The discount cannot exceed the line amount."})


class PurchaseReceipt(ImmutableModel):
    """A posted goods receipt (GRN). Accepted quantities enter stock; rejected quantities do not (FR-014)."""

    receipt_number = models.CharField(max_length=20, unique=True, editable=False)
    purchase = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, related_name="+")
    received_date = models.DateField()
    notes = models.TextField(max_length=1000, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(auto_now_add=True)
    # Guards against double posting when a form is submitted twice.
    submission_key = models.UUIDField(unique=True)

    class Meta:
        ordering = ["-posted_at", "-id"]
        default_permissions = ("view", "add")

    def __str__(self) -> str:
        return self.receipt_number

    @property
    def stock_movement(self):
        """The stock movement posted for the accepted quantities, if any were accepted."""
        from apps.inventory.models import StockMovement

        return StockMovement.objects.filter(
            source_type=self._meta.label_lower, source_id=str(self.pk)
        ).first()


class PurchaseReceiptItem(ImmutableModel):
    receipt = models.ForeignKey(PurchaseReceipt, on_delete=models.PROTECT, related_name="items")
    purchase_item = models.ForeignKey(
        PurchaseOrderItem, on_delete=models.PROTECT, related_name="receipt_items"
    )
    received_qty = models.DecimalField(**QUANTITY)
    accepted_qty = models.DecimalField(**QUANTITY)
    rejected_qty = models.DecimalField(**QUANTITY)
    unit_cost = models.DecimalField(**UNIT_COST)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=Q(received_qty__gt=0, accepted_qty__gte=0, rejected_qty__gte=0),
                name="purchases_receipt_item_quantities",
            ),
            models.CheckConstraint(
                condition=Q(received_qty=F("accepted_qty") + F("rejected_qty")),
                name="purchases_receipt_item_reconciles",
            ),
        ]
