"""Warehouses and stock locations (ERD 4.6, SRS FR-023, FR-065).

A vehicle used for route sales is a warehouse of type "vehicle", so stock issued to a
salesman stays in the company's stock ledger while it is on the road.
"""

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.fields import CodeField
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
