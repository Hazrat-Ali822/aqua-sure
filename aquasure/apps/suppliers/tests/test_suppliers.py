from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.catalog.models import Unit, UnitType
from apps.core.tests.helpers import make_user, sync_roles
from apps.materials.models import RawMaterial
from apps.suppliers.models import Supplier, SupplierContact

# The part of the supplier form that lists "More contacts"; the browser always sends it.
NO_CONTACT_ROWS = {
    "items-TOTAL_FORMS": "0",
    "items-INITIAL_FORMS": "0",
    "items-MIN_NUM_FORMS": "0",
    "items-MAX_NUM_FORMS": "1000",
}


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
            **NO_CONTACT_ROWS,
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


class SupplierAddressTests(TestCase):
    """A new supplier, or a registered one whose address changed, can pick a saved address or type one."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.cap_maker = Supplier.objects.create(
            supplier_code="SUP-1", name="Cap Maker", address="Plot 4, Industrial Area"
        )
        Supplier.objects.create(supplier_code="SUP-2", name="Label Shop", address="Plot 4, Industrial Area")
        Supplier.objects.create(supplier_code="SUP-3", name="Film Traders", address="12 Mall Road")
        Supplier.objects.create(supplier_code="SUP-4", name="No Address")

    def setUp(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))

    def post(self, url, address):
        return self.client.post(
            url,
            {
                "supplier_code": "sup-1",
                "name": "Cap Maker",
                "contact_person": "",
                "phone": "",
                "email": "",
                "address": address,
                "tax_number": "",
                "payment_terms_days": "30",
                "active": "on",
                **NO_CONTACT_ROWS,
            },
        )

    def test_the_address_box_offers_saved_addresses_most_used_first(self):
        for url in (
            reverse("suppliers:supplier_create"),
            reverse("suppliers:supplier_update", args=[self.cap_maker.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(
                    response.context["suggestions"],
                    {"supplier-addresses": ["Plot 4, Industrial Area", "12 Mall Road"]},
                )
                self.assertContains(response, 'list="supplier-addresses"')
                self.assertContains(response, '<datalist id="supplier-addresses">', count=1)
                self.assertContains(response, "Type it, or start typing to pick one already saved.")

    def test_a_registered_supplier_can_move_to_an_address_typed_in(self):
        response = self.post(reverse("suppliers:supplier_update", args=[self.cap_maker.pk]), "88 New Estate")
        self.assertRedirects(response, reverse("suppliers:supplier_list"))
        self.cap_maker.refresh_from_db()
        self.assertEqual(self.cap_maker.address, "88 New Estate")

    def test_a_registered_supplier_can_move_to_a_saved_address(self):
        response = self.post(reverse("suppliers:supplier_update", args=[self.cap_maker.pk]), "12 Mall Road")
        self.assertRedirects(response, reverse("suppliers:supplier_list"))
        self.cap_maker.refresh_from_db()
        self.assertEqual(self.cap_maker.address, "12 Mall Road")

    def test_suppliers_are_found_by_a_word_of_the_address(self):
        response = self.client.get(reverse("suppliers:supplier_list"), {"q": "mall"})
        self.assertEqual([row["object"].name for row in response.context["rows"]], ["Film Traders"])


class SupplierContactTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.supplier = Supplier.objects.create(supplier_code="SES", name="SES Group")

    def setUp(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))

    def post_edit(self, rows, existing=0):
        data = {
            "supplier_code": "SES",
            "name": "SES Group",
            "payment_terms_days": "0",
            "active": "on",
            "items-TOTAL_FORMS": str(len(rows)),
            "items-INITIAL_FORMS": str(existing),
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
        }
        for number, row in enumerate(rows):
            for key, value in row.items():
                data[f"items-{number}-{key}"] = value
        return self.client.post(reverse("suppliers:supplier_update", args=[self.supplier.pk]), data)

    def test_several_contacts_are_saved_and_an_empty_row_is_ignored(self):
        response = self.post_edit(
            [
                {"name": "Shahadat Qari", "role": "Label incharge", "phone": "+92 301 1117881"},
                {"name": "Accounts desk", "role": "Accounts"},
                {"name": "", "role": "", "phone": ""},
            ]
        )
        self.assertRedirects(response, reverse("suppliers:supplier_list"))
        self.assertEqual(
            sorted(self.supplier.contacts.values_list("name", flat=True)), ["Accounts desk", "Shahadat Qari"]
        )

    def test_a_contact_can_be_removed_and_a_phone_is_checked(self):
        contact = SupplierContact.objects.create(supplier=self.supplier, name="Old contact")
        bad = self.post_edit([{"id": str(contact.pk), "name": "Old contact", "phone": "abc"}], existing=1)
        self.assertEqual(bad.status_code, 400)
        gone = self.post_edit([{"id": str(contact.pk), "name": "Old contact", "DELETE": "on"}], existing=1)
        self.assertEqual(gone.status_code, 302)
        self.assertFalse(self.supplier.contacts.exists())

    def test_the_page_offers_more_contacts_and_the_list_finds_a_contact(self):
        SupplierContact.objects.create(supplier=self.supplier, name="Shahadat Qari", phone="+923011117881")
        SupplierContact.objects.create(supplier=self.supplier, name="Shahadat Ali", phone="+923001234567")
        page = self.client.get(reverse("suppliers:supplier_update", args=[self.supplier.pk]))
        self.assertContains(page, "More contacts")
        self.assertContains(page, "Add another contact")
        listing = self.client.get(reverse("suppliers:supplier_list"), {"q": "Shahadat"})
        self.assertEqual(len(listing.context["rows"]), 1)
