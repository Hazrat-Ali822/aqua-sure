"""Salesman commission (SRS FR-051 to FR-054, workflow 6.4; ERD 4.9).

A plan says what commission is based on; its rules say how much. A salesman is assigned to one
plan at a time. A calculation for a payroll period takes every source transaction not yet
commissioned (invoice lines, returns, collections), keeps the rule, basis, rate and amount used
for each one (FR-053), and is approved before payroll includes it. A sales return reverses the
commission earned on the returned goods, at the rate originally paid (FR-054).
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.core.fields import MONEY, QUANTITY, CodeField
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO


class CommissionBasis(models.TextChoices):
    INVOICE_VALUE = "invoice_value", "Invoice value"
    GROSS_PROFIT = "gross_profit", "Gross profit"
    PRODUCT_QUANTITY = "product_quantity", "Quantity sold"
    DELIVERED_QUANTITY = "delivered_quantity", "Quantity delivered on routes"
    COLLECTED_AMOUNT = "collected_amount", "Amount collected"


QUANTITY_BASES = frozenset({CommissionBasis.PRODUCT_QUANTITY, CommissionBasis.DELIVERED_QUANTITY})


class CommissionPlan(TimeStampedModel):
    code = CodeField()
    name = models.CharField(max_length=120)
    basis = models.CharField(max_length=30, choices=CommissionBasis.choices)
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(basis__in=CommissionBasis.values), name="commission_plan_basis_valid"
            )
        ]

    def __str__(self) -> str:
        return self.name


class RuleType(models.TextChoices):
    PERCENTAGE = "percentage", "Percentage of the basis"
    PER_UNIT = "per_unit", "Amount per unit"
    TARGET_BONUS = "target_bonus", "Target bonus (once per period)"


class CommissionRule(models.Model):
    """How much a plan pays. The rule with the lowest priority number that matches wins.

    A rule matches when the salesman's total basis for the period is within its range (tiers)
    and, for product rules, the line is for that product.
    """

    plan = models.ForeignKey(CommissionPlan, on_delete=models.CASCADE, related_name="rules")
    product_variant = models.ForeignKey(
        "catalog.ProductVariant",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Leave empty for all products.",
    )
    rule_type = models.CharField(max_length=20, choices=RuleType.choices, default=RuleType.PERCENTAGE)
    rate = models.DecimalField(
        max_digits=14, decimal_places=4, help_text="Percent, PKR per unit, or the bonus in PKR."
    )
    min_basis = models.DecimalField(
        "from period total", max_digits=14, decimal_places=2, default=ZERO, help_text="Lower end of the tier."
    )
    max_basis = models.DecimalField(
        "to period total",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Upper end of the tier; empty for no limit.",
    )
    priority = models.PositiveSmallIntegerField(
        default=100, help_text="Lower numbers win when rules overlap."
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["priority", "id"]
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(rate__gte=0), name="commission_rule_rate_non_negative"),
            models.CheckConstraint(
                condition=Q(rule_type__in=RuleType.values), name="commission_rule_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(max_basis__isnull=True) | Q(max_basis__gte=F("min_basis")),
                name="commission_rule_range_ordered",
            ),
            models.CheckConstraint(
                condition=~Q(rule_type=RuleType.TARGET_BONUS) | Q(product_variant__isnull=True),
                name="commission_bonus_not_per_product",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_rule_type_display()} {self.rate}"

    def clean(self):
        plan = getattr(self, "plan", None)
        if plan is None:
            return
        if plan.basis == CommissionBasis.COLLECTED_AMOUNT:
            if self.product_variant_id:
                raise ValidationError("Collections are not per product, so this rule cannot name one.")
            if self.rule_type == RuleType.PER_UNIT:
                raise ValidationError("Collections have no units. Use a percentage or a target bonus.")
        if self.rule_type == RuleType.TARGET_BONUS and self.product_variant_id:
            raise ValidationError("A target bonus applies to the whole period, not to one product.")

    def covers(self, total) -> bool:
        return self.min_basis <= total and (self.max_basis is None or total <= self.max_basis)


class CommissionAssignment(TimeStampedModel):
    """Which plan a salesman is on, effective-dated (BR-005)."""

    employee = models.ForeignKey(
        "employees.Employee", on_delete=models.PROTECT, related_name="commission_assignments"
    )
    plan = models.ForeignKey(CommissionPlan, on_delete=models.PROTECT, related_name="assignments")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["employee__full_name", "-effective_from"]
        verbose_name = "plan assignment"
        constraints = [
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="commission_assignment_dates_ordered",
            )
        ]

    def __str__(self) -> str:
        return f"{self.employee.full_name} on {self.plan}"

    def clean(self):
        if not (self.employee_id and self.effective_from):
            return
        overlapping = CommissionAssignment.objects.filter(employee_id=self.employee_id).exclude(pk=self.pk)
        overlapping = overlapping.filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from)
        )
        if self.effective_to:
            overlapping = overlapping.filter(effective_from__lte=self.effective_to)
        if overlapping.exists():
            raise ValidationError("The salesman is already on a plan for part of these dates. End it first.")


class CalculationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"


class CommissionCalculation(TimeStampedModel):
    calculation_number = models.CharField(max_length=20, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="commissions")
    period = models.ForeignKey("payroll.PayrollPeriod", on_delete=models.PROTECT, related_name="commissions")
    status = models.CharField(
        max_length=20, choices=CalculationStatus.choices, default=CalculationStatus.DRAFT
    )
    # Negative when returns in the period reversed more commission than was earned.
    amount = models.DecimalField(**MONEY, default=ZERO)
    calculated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    calculated_at = models.DateTimeField()
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # The payroll line that pays it; one payroll includes a calculation at most once.
    payroll_item = models.OneToOneField(
        "payroll.PayrollItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="commission"
    )

    class Meta:
        ordering = ["-period__start_date", "employee__full_name"]
        default_permissions = ("view", "add", "change")
        permissions = [
            ("approve_commissioncalculation", "Can approve commission"),
            ("view_all_commission", "Can view every salesman's commission"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["employee", "period"], name="commission_one_per_employee_period"),
            models.CheckConstraint(
                condition=Q(status__in=CalculationStatus.values), name="commission_calculation_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(status=CalculationStatus.DRAFT)
                | Q(approved_by__isnull=False, approved_at__isnull=False),
                name="commission_approved_has_approver",
            ),
            models.CheckConstraint(
                condition=Q(payroll_item__isnull=True) | Q(status=CalculationStatus.APPROVED),
                name="commission_only_approved_in_payroll",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.calculation_number} ({self.employee.full_name}, {self.period})"


class CommissionLine(models.Model):
    """One source transaction and the rule, basis, rate and amount applied to it (FR-053).

    Each invoice line, return line and collection is commissioned once only.
    """

    calculation = models.ForeignKey(CommissionCalculation, on_delete=models.CASCADE, related_name="lines")
    plan = models.ForeignKey(CommissionPlan, on_delete=models.PROTECT, related_name="+")
    rule = models.ForeignKey(
        CommissionRule, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    rule_text = models.CharField("rule applied", max_length=120, blank=True)
    invoice_item = models.ForeignKey(
        "sales.SalesInvoiceItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    return_item = models.ForeignKey(
        "sales.SalesReturnItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    payment = models.ForeignKey(
        "payments.CustomerPayment", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    source_date = models.DateField(null=True, blank=True)
    description = models.CharField(max_length=255)
    basis_amount = models.DecimalField(max_digits=14, decimal_places=3)
    quantity = models.DecimalField(**QUANTITY, default=ZERO)
    rate = models.DecimalField(max_digits=14, decimal_places=4, default=ZERO)
    amount = models.DecimalField(**MONEY)

    class Meta:
        # Period-level lines (target bonus) have no source date and come last.
        ordering = [F("source_date").asc(nulls_last=True), "id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(
                fields=["invoice_item"],
                condition=Q(invoice_item__isnull=False),
                name="commission_invoice_item_once",
            ),
            models.UniqueConstraint(
                fields=["return_item"],
                condition=Q(return_item__isnull=False),
                name="commission_return_item_once",
            ),
            models.UniqueConstraint(
                fields=["payment"], condition=Q(payment__isnull=False), name="commission_payment_once"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.description}: {self.amount:,.2f}"
