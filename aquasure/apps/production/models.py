"""Recipes, production batches and quality checks (SRS FR-016 to FR-022, ERD 4.5, workflow 6.2).

Quality limits come from the owner's approved laboratory and regulatory requirements; the
software records parameters and results but never assumes a standard (FR-022).
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from apps.core.fields import MONEY, QUANTITY, UNIT_COST, CodeField
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO

POSITIVE_QUANTITY = [MinValueValidator(Decimal("0.001"))]
MEASUREMENT = {"max_digits": 14, "decimal_places": 4}


class QualityParameter(TimeStampedModel):
    code = CodeField()
    name = models.CharField(max_length=80)
    unit = models.CharField(max_length=20, blank=True, help_text="For example pH, mg/L, NTU, CFU/100 mL.")
    min_value = models.DecimalField("minimum", **MEASUREMENT, null=True, blank=True)
    max_value = models.DecimalField("maximum", **MEASUREMENT, null=True, blank=True)
    limit_source = models.CharField(
        max_length=200,
        blank=True,
        help_text="The approved standard or laboratory instruction the limits come from.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(min_value__isnull=True)
                | Q(max_value__isnull=True)
                | Q(max_value__gte=F("min_value")),
                name="production_parameter_range_valid",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.unit})" if self.unit else self.name

    def clean(self):
        if self.min_value is not None and self.max_value is not None and self.max_value < self.min_value:
            raise ValidationError({"max_value": "The maximum cannot be lower than the minimum."})


class RecipeStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"


class Recipe(TimeStampedModel):
    """A versioned bill of materials for one variant (FR-016). Approved versions never change (BR-005)."""

    product_variant = models.ForeignKey(
        "catalog.ProductVariant", on_delete=models.PROTECT, related_name="recipes"
    )
    recipe_code = CodeField(unique=False)
    version = models.PositiveIntegerField(editable=False)
    output_qty = models.DecimalField(
        "output quantity",
        **QUANTITY,
        validators=POSITIVE_QUANTITY,
        help_text="How many units of the variant the material quantities below produce.",
    )
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True, editable=False)
    status = models.CharField(
        max_length=20, choices=RecipeStatus.choices, default=RecipeStatus.DRAFT, editable=False
    )
    notes = models.TextField(max_length=1000, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["product_variant__sku", "recipe_code", "-version"]
        permissions = [("approve_recipe", "Can approve recipes")]
        constraints = [
            models.UniqueConstraint(
                fields=["product_variant", "recipe_code", "version"], name="production_recipe_unique_version"
            ),
            models.CheckConstraint(condition=Q(output_qty__gt=0), name="production_recipe_output_positive"),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="production_recipe_period_valid",
            ),
            models.CheckConstraint(
                condition=Q(status=RecipeStatus.DRAFT)
                | Q(approved_by__isnull=False, approved_at__isnull=False),
                name="production_recipe_approved_has_approver",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.recipe_code} v{self.version} ({self.product_variant.sku})"

    @property
    def is_editable(self) -> bool:
        return self.status == RecipeStatus.DRAFT


class RecipeItem(models.Model):
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="items")
    raw_material = models.ForeignKey("materials.RawMaterial", on_delete=models.PROTECT, related_name="+")
    quantity_required = models.DecimalField(
        **QUANTITY,
        validators=POSITIVE_QUANTITY,
        help_text="In the material's own unit, for the recipe output.",
    )
    wastage_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO), MaxValueValidator(Decimal("100"))],
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["recipe", "raw_material"], name="production_recipe_item_unique"),
            models.CheckConstraint(
                condition=Q(quantity_required__gt=0), name="production_recipe_item_qty_positive"
            ),
            models.CheckConstraint(
                condition=Q(wastage_percent__gte=0, wastage_percent__lte=100),
                name="production_recipe_item_wastage",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.raw_material} x {self.quantity_required}"


class BatchStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class ProductionBatch(TimeStampedModel):
    """A production run (FR-017). Completing it posts consumption and accepted output to stock."""

    class ShortfallReason(models.TextChoices):
        MATERIAL_SHORT = "material_short", "Material ran short"
        MACHINE_BREAKDOWN = "machine_breakdown", "Machine breakdown"
        POWER_CUT = "power_cut", "Power cut"
        BAD_MATERIAL = "bad_material", "Bad material"
        OTHER = "other", "Other"

    batch_number = models.CharField(max_length=20, unique=True, editable=False)
    product_variant = models.ForeignKey(
        "catalog.ProductVariant", on_delete=models.PROTECT, related_name="batches"
    )
    recipe = models.ForeignKey(Recipe, on_delete=models.PROTECT, related_name="batches", editable=False)
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Materials are taken from, and accepted output goes into, this warehouse.",
    )
    production_date = models.DateField()
    planned_qty = models.DecimalField("planned output", **QUANTITY, validators=POSITIVE_QUANTITY)
    supervisor = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supervised_batches",
    )
    status = models.CharField(
        max_length=20, choices=BatchStatus.choices, default=BatchStatus.PLANNED, editable=False
    )
    notes = models.TextField(max_length=1000, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )
    # Filled in when the batch is completed.
    actual_qty = models.DecimalField("actual output", **QUANTITY, null=True, blank=True, editable=False)
    accepted_qty = models.DecimalField(**QUANTITY, null=True, blank=True, editable=False)
    rejected_qty = models.DecimalField(**QUANTITY, null=True, blank=True, editable=False)
    material_cost = models.DecimalField(**MONEY, null=True, blank=True, editable=False)
    unit_cost = models.DecimalField(
        "cost per accepted unit", **UNIT_COST, null=True, blank=True, editable=False
    )
    completed_at = models.DateTimeField(null=True, blank=True, editable=False)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    completion_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    shortfall_reason = models.CharField(
        "why fewer", max_length=20, choices=ShortfallReason.choices, blank=True, editable=False
    )
    shortfall_note = models.CharField(max_length=255, blank=True, editable=False)

    class Meta:
        ordering = ["-production_date", "-id"]
        verbose_name_plural = "production batches"
        constraints = [
            models.CheckConstraint(condition=Q(planned_qty__gt=0), name="production_batch_planned_positive"),
            models.CheckConstraint(
                condition=~Q(status=BatchStatus.COMPLETED)
                | Q(
                    actual_qty__gt=0,
                    accepted_qty__gte=0,
                    rejected_qty__gte=0,
                    actual_qty=F("accepted_qty") + F("rejected_qty"),
                    completed_at__isnull=False,
                ),
                name="production_batch_output_reconciles",
            ),
        ]

    def __str__(self) -> str:
        return self.batch_number

    @property
    def has_failed_checks(self) -> bool:
        return self.quality_checks.filter(result=CheckResult.FAIL).exists()


class ProductionConsumption(models.Model):
    """Planned material use from the recipe, and the actual use recorded at completion."""

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="consumptions")
    raw_material = models.ForeignKey("materials.RawMaterial", on_delete=models.PROTECT, related_name="+")
    planned_qty = models.DecimalField(**QUANTITY)
    actual_qty = models.DecimalField(**QUANTITY, null=True, blank=True)
    unit_cost = models.DecimalField(**UNIT_COST, null=True, blank=True)
    total_cost = models.DecimalField(**MONEY, null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "raw_material"], name="production_consumption_unique"),
            models.CheckConstraint(
                condition=Q(planned_qty__gte=0) & (Q(actual_qty__isnull=True) | Q(actual_qty__gte=0)),
                name="production_consumption_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.raw_material} for {self.batch}"


class CheckResult(models.TextChoices):
    PASS = "pass", "Pass"
    FAIL = "fail", "Fail"
    RECORDED = "recorded", "Recorded (no limits set)"


class QualityCheck(models.Model):
    """A measured parameter for a batch, with the limits that applied at the time (FR-021)."""

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="quality_checks")
    parameter = models.ForeignKey(QualityParameter, on_delete=models.PROTECT, related_name="+")
    parameter_name = models.CharField(max_length=80)
    unit = models.CharField(max_length=20, blank=True)
    min_value = models.DecimalField(**MEASUREMENT, null=True, blank=True)
    max_value = models.DecimalField(**MEASUREMENT, null=True, blank=True)
    measured_value = models.DecimalField(**MEASUREMENT)
    result = models.CharField(max_length=10, choices=CheckResult.choices)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    checked_at = models.DateTimeField()
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["parameter_name"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "parameter"], name="production_check_unique_parameter"),
            models.CheckConstraint(
                condition=Q(result__in=CheckResult.values), name="production_check_result_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.parameter_name} {self.measured_value} ({self.get_result_display()})"

    @staticmethod
    def evaluate(parameter: QualityParameter, measured: Decimal) -> str:
        if parameter.min_value is None and parameter.max_value is None:
            return CheckResult.RECORDED
        if parameter.min_value is not None and measured < parameter.min_value:
            return CheckResult.FAIL
        if parameter.max_value is not None and measured > parameter.max_value:
            return CheckResult.FAIL
        return CheckResult.PASS
