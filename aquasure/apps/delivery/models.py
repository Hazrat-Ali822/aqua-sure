"""Vehicles (ERD 4.8). Company and employee-owned (personal) vehicles are both supported."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.fields import QUANTITY, CodeField
from apps.core.models import TimeStampedModel


class OwnershipType(models.TextChoices):
    COMPANY = "company", "Company-owned"
    PERSONAL = "personal", "Employee-owned (personal)"


class VehicleType(models.TextChoices):
    PICKUP = "pickup", "Pickup"
    VAN = "van", "Van"
    TRUCK = "truck", "Truck"
    LOADER_RICKSHAW = "loader_rickshaw", "Loader rickshaw"
    MOTORCYCLE = "motorcycle", "Motorcycle"
    OTHER = "other", "Other"


class Vehicle(TimeStampedModel):
    registration_number = CodeField(help_text="As on the registration book, for example LEB-1234.")
    vehicle_type = models.CharField(max_length=20, choices=VehicleType.choices)
    ownership_type = models.CharField(
        max_length=20, choices=OwnershipType.choices, default=OwnershipType.COMPANY
    )
    owner_employee = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_vehicles",
        help_text="Required for employee-owned vehicles.",
    )
    capacity_value = models.DecimalField(
        **QUANTITY, null=True, blank=True, validators=[MinValueValidator(Decimal("0.001"))]
    )
    capacity_unit = models.ForeignKey(
        "catalog.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["registration_number"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(ownership_type=OwnershipType.PERSONAL) & Q(owner_employee__isnull=False))
                | (Q(ownership_type=OwnershipType.COMPANY) & Q(owner_employee__isnull=True)),
                name="delivery_vehicle_owner_matches_ownership",
            ),
            models.CheckConstraint(
                condition=Q(capacity_value__isnull=True, capacity_unit__isnull=True)
                | Q(capacity_value__isnull=False, capacity_unit__isnull=False),
                name="delivery_vehicle_capacity_complete",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.registration_number} ({self.get_vehicle_type_display()})"

    def clean(self):
        errors = {}
        if self.ownership_type == OwnershipType.PERSONAL and not self.owner_employee_id:
            errors["owner_employee"] = "Choose the employee who owns this vehicle."
        if self.ownership_type == OwnershipType.COMPANY and self.owner_employee_id:
            errors["owner_employee"] = "Company-owned vehicles have no employee owner."
        if (self.capacity_value is None) != (self.capacity_unit_id is None):
            errors["capacity_unit"] = "Enter both the capacity and its unit, or neither."
        if errors:
            raise ValidationError(errors)
