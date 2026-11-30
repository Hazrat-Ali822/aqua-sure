"""Warehouses and stock locations (ERD 4.6, SRS FR-023, FR-065).

A vehicle used for route sales is a warehouse of type "vehicle", so stock issued to a
salesman stays in the company's stock ledger while it is on the road.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.fields import MONEY, QUANTITY, UNIT_COST, CodeField
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel


class WarehouseType(models.TextChoices):
    MAIN = "main", "Main warehouse"
    VEHICLE = "vehicle", "Vehicle stock"
    DAMAGED = "damaged", "Damaged stock"


class Warehouse(TimeStampedModel):
    code = CodeField()
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255, blank=True)
    warehouse_type = models.CharField(
        max_length=20, choices=WarehouseType.choices, default=WarehouseType.MAIN
    )
    vehicle = models.OneToOneField(
        "delivery.Vehicle",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stock_location",
        help_text="Required for vehicle stock locations.",
    )
    custodian_employee = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="custodied_warehouses",
        verbose_name="custodian",
        help_text="The person responsible for the stock held here.",
    )
    is_default = models.BooleanField(
        "default warehouse", default=False, help_text="The main warehouse used when none is chosen."
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["warehouse_type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(warehouse_type=WarehouseType.VEHICLE) & Q(vehicle__isnull=False))
                | (~Q(warehouse_type=WarehouseType.VEHICLE) & Q(vehicle__isnull=True)),
                name="inventory_warehouse_vehicle_matches_type",
            ),
            models.UniqueConstraint(
                fields=["is_default"],
                condition=Q(is_default=True),
                name="inventory_one_default_warehouse",
                violation_error_message="Another warehouse is already the default. Unset it first.",
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(warehouse_type=WarehouseType.MAIN, active=True),
                name="inventory_default_is_active_main",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    def clean(self):
        errors = {}
        if self.warehouse_type == WarehouseType.VEHICLE and not self.vehicle_id:
            errors["vehicle"] = "Choose the vehicle that holds this stock."
        if self.warehouse_type != WarehouseType.VEHICLE and self.vehicle_id:
            errors["vehicle"] = "Only vehicle stock locations are linked to a vehicle."
        if self.is_default and (self.warehouse_type != WarehouseType.MAIN or not self.active):
            errors["is_default"] = "Only an active main warehouse can be the default."
        if errors:
            raise ValidationError(errors)


# ---- Stock ledger (FR-024 to FR-029) -----------------------------------------------------------

ONE_ITEM = Q(product_variant__isnull=False, raw_material__isnull=True) | Q(
    product_variant__isnull=True, raw_material__isnull=False
)


class MovementType(models.TextChoices):
    PURCHASE_RECEIPT = "purchase_receipt", "Purchase receipt"
    PRODUCTION_CONSUMPTION = "production_consumption", "Production consumption"
    PRODUCTION_OUTPUT = "production_output", "Production output"
    ADJUSTMENT = "adjustment", "Stock adjustment"
    REVERSAL = "reversal", "Reversal"
    TRANSFER_OUT = "transfer_out", "Transfer out"
    TRANSFER_IN = "transfer_in", "Transfer in"
    SALE = "sale", "Sale"
    SALES_RETURN = "sales_return", "Sales return"
    SHORTAGE = "shortage", "Salesman shortage"


class AdjustmentReason(models.TextChoices):
    OPENING = "opening", "Opening stock"
    COUNT = "count", "Stock count correction"
    DAMAGE = "damage", "Damage or breakage"
    LOSS = "loss", "Loss or theft"
    OTHER = "other", "Other"


class StockMovement(ImmutableModel):
    """A posted, source-linked stock document. Never edited; corrected by a reversal (FR-027)."""

    movement_number = models.CharField(max_length=20, unique=True, editable=False)
    movement_type = models.CharField(max_length=30, choices=MovementType.choices)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="movements")
    movement_date = models.DateField()
    # The business document that caused this movement, as "app_label.model" and its primary key.
    source_type = models.CharField(max_length=60, blank=True)
    source_id = models.CharField(max_length=40, blank=True)
    source_number = models.CharField(max_length=30, blank=True)
    reason = models.CharField(max_length=20, choices=AdjustmentReason.choices, blank=True)
    notes = models.TextField(max_length=1000, blank=True)
    reverses = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    # Set for movements entered directly on a form, so a double submission posts once.
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-posted_at", "-id"]
        default_permissions = ("view", "add")
        permissions = [("reverse_stockmovement", "Can reverse stock adjustments")]
        indexes = [models.Index(fields=["source_type", "source_id"], name="inventory_movement_source_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(movement_type__in=MovementType.values), name="inventory_movement_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(reverses__isnull=True) | Q(movement_type=MovementType.REVERSAL),
                name="inventory_movement_reversal_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.movement_number} ({self.get_movement_type_display()})"


class StockMovementLine(ImmutableModel):
    """One item moving in or out. Exactly one item and exactly one direction per line."""

    movement = models.ForeignKey(StockMovement, on_delete=models.PROTECT, related_name="lines")
    product_variant = models.ForeignKey(
        "catalog.ProductVariant", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    raw_material = models.ForeignKey(
        "materials.RawMaterial", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    qty_in = models.DecimalField(**QUANTITY, default=Decimal("0"))
    qty_out = models.DecimalField(**QUANTITY, default=Decimal("0"))
    unit_cost = models.DecimalField(**UNIT_COST)
    total_cost = models.DecimalField(**MONEY)
    # Balance of this item in this warehouse right after the line was posted.
    quantity_after = models.DecimalField(**QUANTITY)
    average_cost_after = models.DecimalField(**UNIT_COST)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(condition=ONE_ITEM, name="inventory_line_one_item"),
            models.CheckConstraint(
                condition=(Q(qty_in__gt=0) & Q(qty_out=0)) | (Q(qty_out__gt=0) & Q(qty_in=0)),
                name="inventory_line_one_direction",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0, total_cost__gte=0, quantity_after__gte=0),
                name="inventory_line_non_negative",
            ),
        ]

    @property
    def item(self):
        return self.product_variant or self.raw_material

    @property
    def quantity(self) -> Decimal:
        return self.qty_in or self.qty_out


class StockBalance(models.Model):
    """Current quantity, value and weighted-average cost per warehouse and item.

    A projection of the movement ledger (FR-028), changed only by ``inventory.services``
    while the row is locked. On-hand stock can never go negative (FR-026).

    ``total_value`` is the exact sum of the posted line totals, so stock value always
    reconciles to the ledger to the paisa; ``average_cost`` is derived from it.
    """

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="balances")
    product_variant = models.ForeignKey(
        "catalog.ProductVariant", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    raw_material = models.ForeignKey(
        "materials.RawMaterial", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    quantity_on_hand = models.DecimalField(**QUANTITY, default=Decimal("0"))
    total_value = models.DecimalField(**MONEY, default=Decimal("0"))
    average_cost = models.DecimalField(**UNIT_COST, default=Decimal("0"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(condition=ONE_ITEM, name="inventory_balance_one_item"),
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=0), name="inventory_balance_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(average_cost__gte=0, total_value__gte=0),
                name="inventory_balance_cost_non_negative",
            ),
            models.CheckConstraint(
                condition=~Q(quantity_on_hand=0) | Q(total_value=0),
                name="inventory_balance_no_value_without_stock",
            ),
            models.UniqueConstraint(
                fields=["warehouse", "product_variant"],
                condition=Q(product_variant__isnull=False),
                name="inventory_balance_unique_variant",
            ),
            models.UniqueConstraint(
                fields=["warehouse", "raw_material"],
                condition=Q(raw_material__isnull=False),
                name="inventory_balance_unique_material",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.item} in {self.warehouse}: {self.quantity_on_hand}"

    @property
    def item(self):
        return self.product_variant or self.raw_material

    @property
    def value(self) -> Decimal:
        return self.total_value
