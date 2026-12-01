"""Operating expenses (SRS FR-062, workflow 6.5; ERD 4.10).

An expense is entered as a draft and posts nothing until it is approved. On approval it is
expensed and either paid (from a cash or bank account, or from a salesman's route cash) or
recognised as a payable that is paid later. Approved expenses never change.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.fields import MONEY, NON_NEGATIVE, CodeField
from apps.core.models import TimeStampedModel


class ExpenseCategory(TimeStampedModel):
    code = CodeField()
    name = models.CharField(max_length=120)
    expense_account = models.ForeignKey(
        "accounting.Account",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The expense account in the chart of accounts.",
    )
    allowed_on_route = models.BooleanField(
        "can be paid from route cash",
        default=False,
        help_text="For example fuel and tolls a salesman pays on the road from cash collected.",
    )
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "expense categories"

    def __str__(self) -> str:
        return self.name


class PaymentMode(models.TextChoices):
    PAID = "paid", "Paid now"
    UNPAID = "unpaid", "To be paid later"
    ROUTE_CASH = "route_cash", "Paid from a salesman's route cash"


class ExpenseStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    CANCELLED = "cancelled", "Cancelled"


class Expense(TimeStampedModel):
    expense_number = models.CharField(max_length=20, unique=True, editable=False)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    expense_date = models.DateField()
    description = models.CharField(max_length=255)
    payee = models.CharField(
        max_length=120, blank=True, help_text="Who was paid, for example the fuel station."
    )
    amount = models.DecimalField(**MONEY, validators=NON_NEGATIVE)
    payment_mode = models.CharField(max_length=20, choices=PaymentMode.choices, default=PaymentMode.PAID)
    paid_from = models.ForeignKey(
        "accounting.Account",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The cash or bank account the money left.",
    )
    load = models.ForeignKey(
        "route_sales.SalesmanLoad",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="expenses",
        help_text="The load whose collected cash paid this expense.",
    )
    receipt_reference = models.CharField(
        "bill or receipt number", max_length=60, blank=True, help_text="The supporting document."
    )
    status = models.CharField(max_length=20, choices=ExpenseStatus.choices, default=ExpenseStatus.DRAFT)
    is_paid = models.BooleanField(default=False, editable=False)
    paid_date = models.DateField(null=True, blank=True, editable=False)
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
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    cancelled_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancel_reason = models.CharField(max_length=500, blank=True, editable=False)

    class Meta:
        ordering = ["-expense_date", "-id"]
        permissions = [
            ("approve_expense", "Can approve expenses"),
            ("pay_expense", "Can pay approved unpaid expenses"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="expenses_amount_positive"),
            models.CheckConstraint(
                condition=Q(status__in=ExpenseStatus.values), name="expenses_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(payment_mode__in=PaymentMode.values), name="expenses_payment_mode_valid"
            ),
            models.CheckConstraint(
                condition=~Q(payment_mode=PaymentMode.ROUTE_CASH) | Q(load__isnull=False),
                name="expenses_route_cash_has_load",
            ),
            models.CheckConstraint(
                condition=~Q(payment_mode=PaymentMode.PAID) | Q(paid_from__isnull=False),
                name="expenses_paid_has_account",
            ),
            models.CheckConstraint(
                condition=Q(status=ExpenseStatus.DRAFT)
                | Q(status=ExpenseStatus.CANCELLED, cancelled_by__isnull=False)
                | Q(status=ExpenseStatus.APPROVED, approved_by__isnull=False, approved_at__isnull=False),
                name="expenses_status_has_actor",
            ),
            models.CheckConstraint(
                condition=Q(is_paid=False)
                | Q(paid_date__isnull=False, paid_from__isnull=False)
                | Q(payment_mode=PaymentMode.ROUTE_CASH, paid_date__isnull=False),
                name="expenses_paid_has_date_and_source",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.expense_number} ({self.category})"

    @property
    def is_draft(self) -> bool:
        return self.status == ExpenseStatus.DRAFT
