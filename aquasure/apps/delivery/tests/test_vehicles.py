from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.catalog.models import Unit, UnitType
from apps.delivery.models import OwnershipType, Vehicle, VehicleType
from apps.employees.models import Employee


class VehicleRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = Employee.objects.create(employee_code="E-1", full_name="Vehicle Owner")
        cls.unit = Unit.objects.create(name="Bottle", symbol="btl", unit_type=UnitType.COUNT)

    def vehicle(self, **kwargs):
        values = {"registration_number": "LEB-1234", "vehicle_type": VehicleType.PICKUP, **kwargs}
        return Vehicle(**values)

    def test_personal_vehicle_requires_owner_and_company_vehicle_has_none(self):
        with self.assertRaisesMessage(ValidationError, "Choose the employee"):
            self.vehicle(ownership_type=OwnershipType.PERSONAL).full_clean()
        with self.assertRaisesMessage(ValidationError, "Company-owned vehicles have no employee owner"):
            self.vehicle(owner_employee=self.owner).full_clean()
        self.vehicle(ownership_type=OwnershipType.PERSONAL, owner_employee=self.owner).full_clean()

    def test_capacity_needs_value_and_unit_together(self):
        with self.assertRaisesMessage(ValidationError, "both the capacity and its unit"):
            self.vehicle(capacity_value=Decimal("120")).full_clean()
        self.vehicle(capacity_value=Decimal("120"), capacity_unit=self.unit).full_clean()

    def test_database_enforces_ownership_rule(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Vehicle.objects.create(
                registration_number="LEB-9",
                vehicle_type=VehicleType.VAN,
                ownership_type=OwnershipType.PERSONAL,
            )

    def test_registration_number_is_stored_upper_case_and_unique(self):
        Vehicle.objects.create(registration_number="leb-1234", vehicle_type=VehicleType.PICKUP)
        self.assertTrue(Vehicle.objects.filter(registration_number="LEB-1234").exists())
        with self.assertRaises(ValidationError):
            self.vehicle(registration_number="Leb-1234").full_clean()
