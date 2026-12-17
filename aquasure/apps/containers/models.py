"""Customer returnable-container ledger (SRS FR-043 to FR-046, FR-073; ERD 4.8).

Containers are tracked separately from water stock (BR-008): a full bottle sold moves the water
out of stock and also puts one container in the customer's hands. Containers are counted by type,
not serialised (FR-045 allows serials later). Refundable deposits are not handled yet: the deposit
policy is an open owner decision (SRS section 11).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.immutable import ImmutableModel


class ContainerTransactionType(models.TextChoices):
    ISSUE = "issue", "Full containers given"
    RETURN = "return", "Empties returned"
    ADJUSTMENT_IN = "adjustment_in", "Adjustment (customer holds more)"
    ADJUSTMENT_OUT = "adjustment_out", "Adjustment (customer holds fewer)"


INCREASING_TYPES = frozenset({ContainerTransactionType.ISSUE, ContainerTransactionType.ADJUSTMENT_IN})
ADJUSTMENT_TYPES = frozenset(
    {ContainerTransactionType.ADJUSTMENT_IN, ContainerTransactionType.ADJUSTMENT_OUT}
)


class ContainerAdjustmentReason(models.TextChoices):
    OPENING = "opening", "Opening balance"
    COUNT = "count", "Count correction"
    LOST = "lost", "Lost by the customer"
    DAMAGED = "damaged", "Damaged at the customer"
    OTHER = "other", "Other"


class ContainerTransaction(ImmutableModel):
    """One posted change to what a customer holds. Never edited; corrected by an adjustment."""

    transaction_number = models.CharField(max_length=20, unique=True, editable=False)
    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="container_transactions"
    )
    container_type = models.ForeignKey("catalog.ContainerType", on_delete=models.PROTECT, related_name="+")
    transaction_type = models.CharField(max_length=20, choices=ContainerTransactionType.choices)
    quantity = models.PositiveIntegerField()
    # What the customer holds of this container type right after this transaction.
    balance_after = models.PositiveIntegerField()
    transaction_date = models.DateField()
    # The document that caused the change (explicit links, ERD section 10). Adjustments have none.
    invoice = models.ForeignKey(
        "sales.SalesInvoice",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="container_transactions",
    )
    sales_return = models.ForeignKey(
        "sales.SalesReturn",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="container_transactions",
    )
    delivery = models.ForeignKey(
        "route_sales.Delivery",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="container_transactions",
    )
    # The giving (a sale, delivery or opening balance) these empties were received against. Empties taken
    # at a sale or delivery name none and count against the oldest one first (see services.pending_issues).
    against = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="returns_against"
    )
    handled_by = models.ForeignKey(
        "employees.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reason = models.CharField(max_length=20, choices=ContainerAdjustmentReason.choices, blank=True)
    notes = models.TextField(max_length=500, blank=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-posted_at", "-id"]
        default_permissions = ("view", "add")
        # "add" also allows corrections; taking empties back is a smaller right of its own.
        permissions = [("receive_empties", "Can receive empty bottles back")]
        indexes = [
            models.Index(fields=["customer", "container_type", "id"], name="containers_txn_customer_idx")
        ]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="containers_txn_quantity_positive"),
            models.CheckConstraint(
                condition=Q(transaction_type__in=ContainerTransactionType.values),
                name="containers_txn_type_valid",
            ),
            models.CheckConstraint(
                condition=~Q(transaction_type__in=sorted(ADJUSTMENT_TYPES)) | ~Q(reason=""),
                name="containers_adjustment_has_reason",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.transaction_number} ({self.get_transaction_type_display()})"

    @property
    def change(self) -> int:
        return self.quantity if self.transaction_type in INCREASING_TYPES else -self.quantity

    @property
    def source_document(self):
        return self.invoice or self.sales_return or self.delivery


class CustomerContainerBalance(models.Model):
    """How many containers of each type a customer holds. A projection of the ledger, changed only
    by ``containers.services`` while the customer row is locked; it can never go negative."""

    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="container_balances"
    )
    container_type = models.ForeignKey("catalog.ContainerType", on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        default_permissions = ("view",)
        ordering = ["customer__name", "container_type__name"]
        constraints = [
            models.UniqueConstraint(fields=["customer", "container_type"], name="containers_balance_unique")
        ]

    def __str__(self) -> str:
        return f"{self.customer}: {self.quantity} x {self.container_type.name}"
