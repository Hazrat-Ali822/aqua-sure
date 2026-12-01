"""Customer receipts and their allocation to invoices (SRS FR-034, FR-035, FR-072; ERD 4.7, section 9).

A receipt is recorded separately from the sale it pays for. Each allocation links one credit
(a receipt or a sales-return credit) to one invoice of the same customer, with explicit foreign
keys rather than a generic reference (ERD section 9). Anything not yet allocated stays as
customer credit. Supplier payments arrive with supplier bills and payables (Sprint 5).
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.fields import MONEY
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    BANK_TRANSFER = "bank_transfer", "Bank transfer"
    MOBILE_WALLET = "mobile_wallet", "Mobile wallet"
    CHEQUE = "cheque", "Cheque"


class CustomerPayment(TimeStampedModel):
    payment_number = models.CharField(max_length=20, unique=True, editable=False)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField()
    amount = models.DecimalField(**MONEY)
    method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    reference = models.CharField(
        max_length=60, blank=True, help_text="Cheque number or bank / wallet transaction ID."
    )
    collected_by = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The salesman who collected the payment on a route.",
    )
    # Running total of allocations, changed only while this row is locked.
    allocated_amount = models.DecimalField(**MONEY, default=ZERO)
    notes = models.TextField(max_length=1000, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-payment_date", "-id"]
        default_permissions = ("view", "add")
        verbose_name = "customer payment"
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0, allocated_amount__gte=0) & Q(allocated_amount__lte=F("amount")),
                name="payments_payment_allocated_within_amount",
            ),
            models.CheckConstraint(
                condition=Q(method__in=PaymentMethod.values), name="payments_method_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.payment_number} ({self.customer.name})"

    @property
    def unapplied_amount(self) -> Decimal:
        return self.amount - self.allocated_amount

    @property
    def is_cash(self) -> bool:
        return self.method == PaymentMethod.CASH


class PaymentAllocation(ImmutableModel):
    """Part of a receipt or a return credit applied to one invoice. Posted allocations never change."""

    invoice = models.ForeignKey("sales.SalesInvoice", on_delete=models.PROTECT, related_name="allocations")
    payment = models.ForeignKey(
        CustomerPayment, null=True, blank=True, on_delete=models.PROTECT, related_name="allocations"
    )
    sales_return = models.ForeignKey(
        "sales.SalesReturn", null=True, blank=True, on_delete=models.PROTECT, related_name="allocations"
    )
    amount = models.DecimalField(**MONEY)
    allocated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    allocated_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payments_allocation_positive"),
            models.CheckConstraint(
                condition=Q(payment__isnull=False, sales_return__isnull=True)
                | Q(payment__isnull=True, sales_return__isnull=False),
                name="payments_allocation_one_source",
            ),
        ]

    def __str__(self) -> str:
        return f"PKR {self.amount:,.2f} to {self.invoice.invoice_number}"

    @property
    def source(self):
        return self.payment or self.sales_return


class SupplierPayment(ImmutableModel):
    """Money paid to a supplier against accounts payable (SRS workflow 6.1, FR-035).

    Goods receipts create the payable; a payment reduces it. Paying more than is owed leaves a
    supplier advance. Posted payments never change.
    """

    payment_number = models.CharField(max_length=20, unique=True, editable=False)
    supplier = models.ForeignKey("suppliers.Supplier", on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField()
    amount = models.DecimalField(**MONEY)
    paid_from = models.ForeignKey(
        "accounting.Account",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The cash or bank account.",
    )
    reference = models.CharField(max_length=60, blank=True, help_text="Cheque number or bank transaction ID.")
    notes = models.TextField(max_length=1000, blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-payment_date", "-id"]
        default_permissions = ("view", "add")
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payments_supplier_payment_positive"),
        ]

    def __str__(self) -> str:
        return f"{self.payment_number} ({self.supplier.name})"
