"""Raw materials and packaging consumables (ERD 4.3), for example caps, labels, preforms and seals."""

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.fields import NON_NEGATIVE, QUANTITY, CodeField
from apps.core.models import TimeStampedModel


class RawMaterialCategory(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "material category"
        verbose_name_plural = "material categories"

    def __str__(self) -> str:
        return self.name


class RawMaterial(TimeStampedModel):
    material_code = CodeField()
    name = models.CharField(max_length=120)
    category = models.ForeignKey(
        RawMaterialCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="materials"
    )
    unit = models.ForeignKey("catalog.Unit", on_delete=models.PROTECT, related_name="+")
    minimum_stock = models.DecimalField(**QUANTITY, default=Decimal("0"), validators=NON_NEGATIVE)
    piece_weight_grams = models.DecimalField(
        "weight of one piece (grams)",
        **QUANTITY,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.001"))],
        help_text="Optional. For counted items such as caps: lets a quantity also be typed in kg.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(minimum_stock__gte=0), name="materials_min_stock_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(piece_weight_grams__isnull=True) | Q(piece_weight_grams__gt=0),
                name="materials_piece_weight_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.material_code})"
