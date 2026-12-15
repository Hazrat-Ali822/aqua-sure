"""Types that are not a fixed list: pick a usual name or type your own (customer, vehicle, packaging)."""

import importlib

from django.apps import apps as django_apps
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.catalog.models import ProductVariant
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.customers.models import CUSTOMER_TYPES, Customer
from apps.customers.tests.test_customers import customer_post
from apps.delivery.models import VEHICLE_TYPES, Vehicle


class CustomerTypeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        Customer.objects.create(customer_code="C-1", name="One", customer_type="Kiosk")
        Customer.objects.create(customer_code="C-2", name="Two", customer_type="Kiosk")
        Customer.objects.create(customer_code="C-3", name="Three", customer_type="Retailer")

    def setUp(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))

    def save(self, customer_type, code="c-9"):
        response = self.client.post(
            reverse("customers:customer_create"),
            customer_post([], customer_code=code, customer_type=customer_type),
        )
        self.assertEqual(
            response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors
        )
        return Customer.objects.get(customer_code=code.upper()).customer_type

    def test_the_form_offers_the_types_in_use_first_then_the_usual_ones(self):
        response = self.client.get(reverse("customers:customer_create"))
        offered = response.context["suggestions"]["customer-types"]
        self.assertEqual(offered[:2], ["Kiosk", "Retailer"])
        self.assertEqual(set(offered), {"Kiosk", *CUSTOMER_TYPES})
        self.assertContains(response, 'list="customer-types"')
        self.assertContains(response, "Pick one, or type your own.")

    def test_a_new_type_can_be_typed_and_is_kept_as_typed(self):
        self.assertEqual(self.save("  Water   shop "), "Water shop")

    def test_a_usual_name_is_saved_the_usual_way_whatever_its_letter_case(self):
        self.assertEqual(self.save("office or BUSINESS"), "Office or business")

    def test_a_name_in_use_is_saved_the_way_it_is_spelled_there(self):
        self.assertEqual(self.save("kiosk"), "Kiosk")

    def test_the_list_shows_and_filters_by_every_type_in_use(self):
        response = self.client.get(reverse("customers:customer_list"), {"type": "Kiosk"})
        self.assertEqual({row["object"].customer_code for row in response.context["rows"]}, {"C-1", "C-2"})
        self.assertContains(response, "Kiosk")
        type_filter = next(
            c["filter"] for c in response.context["filter_controls"] if c["filter"].name == "type"
        )
        options = [name for name, _ in type_filter.options]
        self.assertIn("Kiosk", options)
        self.assertIn("Distributor", options)

    def test_old_fixed_keys_are_rewritten_as_names_and_back(self):
        migration = importlib.import_module("apps.customers.migrations.0003_free_text_type")
        Customer.objects.all().delete()
        Customer.objects.create(customer_code="K-1", name="A", customer_type="walk_in")
        Customer.objects.create(customer_code="K-2", name="B", customer_type="business")
        migration.keys_to_names(django_apps, None)
        self.assertEqual(
            dict(Customer.objects.values_list("customer_code", "customer_type")),
            {"K-1": "Walk-in (unregistered)", "K-2": "Office or business"},
        )
        Customer.objects.create(customer_code="K-3", name="C", customer_type="Kiosk")
        migration.names_to_keys(django_apps, None)
        self.assertEqual(
            dict(Customer.objects.values_list("customer_code", "customer_type")),
            {"K-1": "walk_in", "K-2": "business", "K-3": "other"},
        )


class VehicleTypeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()

    def setUp(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))

    def test_a_vehicle_type_can_be_picked_or_typed(self):
        page = self.client.get(reverse("delivery:vehicle_create"))
        self.assertEqual(page.context["suggestions"]["vehicle-types"], list(VEHICLE_TYPES))
        response = self.client.post(
            reverse("delivery:vehicle_create"),
            {
                "registration_number": "leb-77",
                "vehicle_type": "Water tanker",
                "ownership_type": "company",
                "owner_employee": "",
                "capacity_value": "",
                "capacity_unit": "",
                "active": "on",
            },
        )
        self.assertRedirects(response, reverse("delivery:vehicle_list"))
        vehicle = Vehicle.objects.get(registration_number="LEB-77")
        self.assertEqual(str(vehicle), "LEB-77 (Water tanker)")
        self.assertContains(self.client.get(reverse("delivery:vehicle_list")), "Water tanker")
        # Next time it is one of the names offered.
        again = self.client.get(reverse("delivery:vehicle_create"))
        self.assertEqual(again.context["suggestions"]["vehicle-types"][0], "Water tanker")


class PackagingTypeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.litre = factories.unit("L", "Litre", decimal_places=3)

    def setUp(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))

    def test_the_size_rows_offer_packaging_names_and_take_a_typed_one(self):
        page = self.client.get(reverse("catalog:product_create"))
        self.assertIn("Bottle", page.context["suggestions"]["packaging-types"])
        self.assertContains(page, 'list="packaging-types"')
        data = {
            "product_code": "TANK",
            "name": "Tank water",
            "category": "",
            "new_category": "",
            "description": "",
            "active": "on",
        }
        data.update(
            formset_data(
                [
                    {
                        "sku": "TANK-1000",
                        "capacity_value": "1000",
                        "capacity_unit": str(self.litre.pk),
                        "packaging_type": "water tank",
                        "min_stock": "0",
                        "active": "on",
                    }
                ]
            )
        )
        response = self.client.post(reverse("catalog:product_create"), data)
        self.assertRedirects(response, reverse("catalog:product_list"))
        self.assertEqual(ProductVariant.objects.get(sku="TANK-1000").packaging_type, "water tank")
