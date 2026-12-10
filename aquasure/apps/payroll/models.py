"""Salary structures, salary advances and monthly payroll (SRS FR-048 to FR-056, ERD 4.2 and 4.9).

Salary data is sensitive and has its own permissions. A payroll is prepared as a draft from the
salary structure in effect, adjusted by HR, approved (which freezes it and posts the payroll
accrual) and then paid once. Approved payrolls are never recalculated (FR-055): a correction
goes into a later payroll as an adjustment line.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.fields import MONEY, NON_NEGATIVE, CodeField
from apps.core.formats import show_date
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO


class ComponentType(models.TextChoices):
    EARNING = "earning", "Earning"
    DEDUCTION = "deduction", "Deduction"


class SalaryComponent(TimeStampedModel):
    """A part of monthly pay, for example basic salary, house rent allowance or a fixed deduction."""

    code = CodeField()
    name = models.CharField(max_length=120)
    component_type = models.CharField(max_length=20, choices=ComponentType.choices)
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["component_type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(component_type__in=ComponentType.values), name="payroll_component_type_valid"
            )
        ]

    def __str__(self) -> str:
        return self.name


class SalaryStructureLine(TimeStampedModel):
    """One component of an employee's monthly pay, effective-dated (BR-005)."""

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="salary_lines")
    component = models.ForeignKey(SalaryComponent, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField("monthly amount", **MONEY, validators=NON_NEGATIVE)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True, help_text="Leave empty while it applies.")

    class Meta:
        ordering = ["employee__full_name", "component__name", "-effective_from"]
        verbose_name = "salary structure line"
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payroll_structure_amount_positive"),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="payroll_structure_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.employee.full_name}: {self.component} from {show_date(self.effective_from)}"

    def clean(self):
        if not (self.employee_id and self.component_id and self.effective_from):
            return
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "The end date cannot be before the start date."})
        overlapping = SalaryStructureLine.objects.filter(
            employee_id=self.employee_id, component_id=self.component_id
        ).exclude(pk=self.pk)
        overlapping = overlapping.filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from)
        )
        if self.effective_to:
            overlapping = overlapping.filter(effective_from__lte=self.effective_to)
        if overlapping.exists():
            raise ValidationError(
                "This employee already has this component for part of these dates. "
                "End the earlier line first."
            )


class AdvanceStatus(models.TextChoices):
    OPEN = "open", "Open"
    RECOVERED = "recovered", "Recovered"


class SalaryAdvance(TimeStampedModel):
    """Money paid to an employee ahead of payroll, recovered through payroll deductions (FR-049)."""

    advance_number = models.CharField(max_length=20, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="advances")
    advance_date = models.DateField()
    amount = models.DecimalField(**MONEY)
    paid_from = models.ForeignKey("accounting.Account", on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=255)
    # Deducted through approved payrolls; changed only while this row is locked.
    recovered_amount = models.DecimalField(**MONEY, default=ZERO)
    status = models.CharField(max_length=20, choices=AdvanceStatus.choices, default=AdvanceStatus.OPEN)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-advance_date", "-id"]
        default_permissions = ("view", "add")
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payroll_advance_amount_positive"),
            models.CheckConstraint(
                condition=Q(recovered_amount__gte=0) & Q(recovered_amount__lte=F("amount")),
                name="payroll_advance_recovered_within_amount",
            ),
            models.CheckConstraint(
                condition=Q(status__in=AdvanceStatus.values), name="payroll_advance_status_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.advance_number} ({self.employee.full_name})"

    @property
    def outstanding(self) -> Decimal:
        return self.amount - self.recovered_amount


class PayrollPeriod(TimeStampedModel):
    """One calendar month of pay."""

    name = models.CharField(max_length=20, unique=True)
    start_date = models.DateField(unique=True)
    end_date = models.DateField(unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )

    class Meta:
        ordering = ["-start_date"]
        default_permissions = ("view", "add")
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__lte=F("end_date")), name="payroll_period_dates_ordered"
            )
        ]

    def __str__(self) -> str:
        return self.name


class PayrollStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved, unpaid"
    PAID = "paid", "Paid"


class Payroll(TimeStampedModel):
    """One employee's pay for one period. One per employee and period (FR-056)."""

    payroll_number = models.CharField(max_length=20, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="payrolls")
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="payrolls")
    status = models.CharField(max_length=20, choices=PayrollStatus.choices, default=PayrollStatus.DRAFT)
    # Totals, recalculated from the lines while a draft and frozen on approval.
    total_earnings = models.DecimalField(**MONEY, default=ZERO)
    total_deductions = models.DecimalField(**MONEY, default=ZERO)
    net_pay = models.DecimalField(**MONEY, default=ZERO)
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_from = models.ForeignKey(
        "accounting.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    payment_date = models.DateField(null=True, blank=True)
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period__start_date", "employee__full_name"]
        default_permissions = ("view", "add", "change")
        permissions = [
            ("approve_payroll", "Can approve payroll"),
            ("pay_payroll", "Can record payroll payments"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["employee", "period"], name="payroll_one_per_employee_period"),
            models.CheckConstraint(condition=Q(status__in=PayrollStatus.values), name="payroll_status_valid"),
            models.CheckConstraint(
                condition=Q(total_earnings__gte=0, total_deductions__gte=0)
                & Q(net_pay=F("total_earnings") - F("total_deductions")),
                name="payroll_net_pay_adds_up",
            ),
            # A draft may show deductions above earnings while HR edits it; approval needs net >= 0.
            models.CheckConstraint(
                condition=Q(status=PayrollStatus.DRAFT) | Q(net_pay__gte=0),
                name="payroll_approved_net_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(status=PayrollStatus.DRAFT)
                | Q(approved_by__isnull=False, approved_at__isnull=False),
                name="payroll_approved_has_approver",
            ),
            models.CheckConstraint(
                condition=~Q(status=PayrollStatus.PAID)
                | Q(paid_from__isnull=False, payment_date__isnull=False, paid_by__isnull=False),
                name="payroll_paid_has_payment",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.payroll_number} ({self.employee.full_name}, {self.period})"

    @property
    def is_draft(self) -> bool:
        return self.status == PayrollStatus.DRAFT

    @property
    def accrual_date(self):
        """The date the approved payroll is booked: the period's last day, or the approval day if
        it was approved before the month ended. Payment can be no earlier."""
        if self.approved_at is None:
            return None
        return min(self.period.end_date, timezone.localtime(self.approved_at).date())


class ItemCategory(models.TextChoices):
    BASIC = "basic", "Basic salary"
    ALLOWANCE = "allowance", "Allowance"
    COMMISSION = "commission", "Commission"
    BONUS = "bonus", "Bonus"
    OVERTIME = "overtime", "Overtime"
    OTHER_EARNING = "other_earning", "Other earning or correction"
    SHORTAGE_RECOVERY = "shortage_recovery", "Shortage recovery"
    ADVANCE_RECOVERY = "advance_recovery", "Advance recovery"
    # Commission for the period came out negative because returns exceeded sales (FR-054).
    COMMISSION_CLAWBACK = "commission_clawback", "Commission reversed for returns"
    OTHER_DEDUCTION = "other_deduction", "Other deduction or correction"


EARNING_CATEGORIES = frozenset(
    {
        ItemCategory.BASIC,
        ItemCategory.ALLOWANCE,
        ItemCategory.COMMISSION,
        ItemCategory.BONUS,
        ItemCategory.OVERTIME,
        ItemCategory.OTHER_EARNING,
    }
)
# Lines HR may add by hand; the others come from the salary structure, commission or recoveries.
MANUAL_CATEGORIES = (
    ItemCategory.BONUS,
    ItemCategory.OVERTIME,
    ItemCategory.OTHER_EARNING,
    ItemCategory.OTHER_DEDUCTION,
)


class PayrollItem(models.Model):
    """One earning or deduction line. Lines change only while the payroll is a draft."""

    payroll = models.ForeignKey(Payroll, on_delete=models.CASCADE, related_name="items")
    category = models.CharField(max_length=30, choices=ItemCategory.choices)
    description = models.CharField(max_length=255)
    amount = models.DecimalField(**MONEY)
    # True for lines rebuilt from the salary structure and approved commission.
    automatic = models.BooleanField(default=False)
    component = models.ForeignKey(
        SalaryComponent, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    shortage = models.ForeignKey(
        "route_sales.EmployeeShortage",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="recoveries",
    )
    advance = models.ForeignKey(
        SalaryAdvance, null=True, blank=True, on_delete=models.PROTECT, related_name="recoveries"
    )

    class Meta:
        ordering = ["id"]
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payroll_item_amount_positive"),
            models.CheckConstraint(
                condition=Q(category__in=ItemCategory.values), name="payroll_item_category_valid"
            ),
            models.CheckConstraint(
                condition=(Q(category=ItemCategory.SHORTAGE_RECOVERY) & Q(shortage__isnull=False))
                | (~Q(category=ItemCategory.SHORTAGE_RECOVERY) & Q(shortage__isnull=True)),
                name="payroll_item_shortage_matches_category",
            ),
            models.CheckConstraint(
                condition=(Q(category=ItemCategory.ADVANCE_RECOVERY) & Q(advance__isnull=False))
                | (~Q(category=ItemCategory.ADVANCE_RECOVERY) & Q(advance__isnull=True)),
                name="payroll_item_advance_matches_category",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_category_display()}: {self.amount:,.2f}"

    @property
    def is_earning(self) -> bool:
        return self.category in EARNING_CATEGORIES
