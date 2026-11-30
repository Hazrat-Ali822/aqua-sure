from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.catalog.models import Unit, UnitType
from apps.core.tests.helpers import make_user, sync_roles
from apps.materials.models import RawMaterial
from apps.suppliers.models import Supplier


class PurchasingMasterDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.piece = Unit.objects.create(name="Piece", symbol="pc", unit_type=UnitType.COUNT)
        cls.retired = Unit.objects.create(
            name="Retired", symbol="old", unit_type=UnitType.COUNT, active=False
        )

    def setUp(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))

    def test_create_supplier_and_reject_duplicate_code(self):
        data = {
            "supplier_code": "sup-1",
            "name": "Cap Maker",
            "contact_person": "",
            "phone": "",
            "email": "",
            "address": "",
            "tax_number": "",
            "payment_terms_days": "30",
            "active": "on",
        }
        self.assertRedirects(
            self.client.post(reverse("suppliers:supplier_create"), data), reverse("suppliers:supplier_list")
        )
        self.assertTrue(Supplier.objects.filter(supplier_code="SUP-1").exists())
        response = self.client.post(reverse("suppliers:supplier_create"), {**data, "supplier_code": "SUP-1"})
        self.assertEqual(response.status_code, 400)

    def test_payment_terms_are_bounded(self):
        data = {"supplier_code": "sup-2", "name": "Label Maker", "payment_terms_days": "400", "active": "on"}
        response = self.client.post(reverse("suppliers:supplier_create"), data)
        self.assertEqual(response.status_code, 400)

    def test_material_uses_active_units_only(self):
        form = self.client.get(reverse("materials:material_create")).context["form"]
        self.assertNotIn(self.retired, form.fields["unit"].queryset)
        response = self.client.post(
            reverse("materials:material_create"),
            {
                "material_code": "cap-55",
                "name": "Cap 55 mm",
                "category": "",
                "unit": str(self.piece.pk),
                "minimum_stock": "500",
                "active": "on",
            },
        )
        self.assertRedirects(response, reverse("materials:material_list"))
        self.assertEqual(RawMaterial.objects.get(material_code="CAP-55").minimum_stock, Decimal("500"))

    def test_negative_minimum_stock_is_rejected(self):
        response = self.client.post(
            reverse("materials:material_create"),
            {"material_code": "cap-56", "name": "Cap", "unit": str(self.piece.pk), "minimum_stock": "-1"},
        )
        self.assertEqual(response.status_code, 400)
