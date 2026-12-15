from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.core.tests.helpers import make_user, sync_roles
from apps.delivery.models import Vehicle, VehicleType
from apps.inventory.models import Warehouse, WarehouseType


class WarehouseRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.vehicle = Vehicle.objects.create(registration_number="LEB-1234", vehicle_type=VehicleType.PICKUP)

    def test_vehicle_location_requires_a_vehicle_and_others_must_not_have_one(self):
        with self.assertRaisesMessage(ValidationError, "Choose the vehicle"):
            Warehouse(code="V1", name="Van stock", warehouse_type=WarehouseType.VEHICLE).full_clean()
        with self.assertRaisesMessage(ValidationError, "Only vehicle stock locations"):
            Warehouse(code="M1", name="Main", vehicle=self.vehicle).full_clean()

    def test_only_one_default_warehouse(self):
        Warehouse.objects.create(code="MAIN", name="Main", is_default=True)
        with self.assertRaisesMessage(ValidationError, "already the default"):
            Warehouse(code="MAIN-2", name="Second", is_default=True).full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Warehouse.objects.create(code="MAIN-3", name="Third", is_default=True)

    def test_default_must_be_an_active_main_warehouse(self):
        with self.assertRaisesMessage(ValidationError, "Only an active main warehouse"):
            Warehouse(
                code="DMG", name="Damaged", warehouse_type=WarehouseType.DAMAGED, is_default=True
            ).full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Warehouse.objects.create(code="OFF", name="Closed", is_default=True, active=False)

    def test_a_vehicle_has_at_most_one_stock_location(self):
        Warehouse.objects.create(
            code="V1", name="Van 1", warehouse_type=WarehouseType.VEHICLE, vehicle=self.vehicle
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Warehouse.objects.create(
                code="V2", name="Van 2", warehouse_type=WarehouseType.VEHICLE, vehicle=self.vehicle
            )


class WarehouseViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.free = Vehicle.objects.create(registration_number="LEB-1", vehicle_type=VehicleType.PICKUP)
        cls.taken = Vehicle.objects.create(registration_number="LEB-2", vehicle_type=VehicleType.PICKUP)
        Warehouse.objects.create(
            code="V-TAKEN", name="Taken", warehouse_type=WarehouseType.VEHICLE, vehicle=cls.taken
        )

    def test_the_address_box_offers_the_godown_addresses_already_saved(self):
        Warehouse.objects.create(code="MAIN-X", name="Yard", address="Plot 4, Industrial Area")
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        response = self.client.get(reverse("inventory:warehouse_create"))
        self.assertEqual(response.context["suggestions"], {"godown-addresses": ["Plot 4, Industrial Area"]})
        self.assertContains(response, 'list="godown-addresses"')

    def test_vehicle_choices_exclude_vehicles_with_a_location(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        form = self.client.get(reverse("inventory:warehouse_create")).context["form"]
        choices = list(form.fields["vehicle"].queryset)
        self.assertIn(self.free, choices)
        self.assertNotIn(self.taken, choices)

    def test_create_vehicle_stock_location(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        response = self.client.post(
            reverse("inventory:warehouse_create"),
            {
                "code": "van-1",
                "name": "Van 1 stock",
                "warehouse_type": "vehicle",
                "vehicle": str(self.free.pk),
                "custodian_employee": "",
                "address": "",
                "active": "on",
            },
        )
        self.assertRedirects(response, reverse("inventory:warehouse_list"))
        self.assertEqual(Warehouse.objects.get(code="VAN-1").vehicle, self.free)

    def test_storekeeper_can_view_but_not_change(self):
        self.client.force_login(make_user("store", roles.STOREKEEPER))
        response = self.client.get(reverse("inventory:warehouse_list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Add warehouse")
        self.assertNotContains(response, ">Edit<")
        self.assertEqual(self.client.get(reverse("inventory:warehouse_create")).status_code, 403)
