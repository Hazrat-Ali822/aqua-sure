"""A dropdown that also takes a new choice typed beside it, and the "add a new ..." link beside a dropdown."""

from urllib.parse import quote, urlencode

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.audit.models import AuditEvent
from apps.catalog.models import ProductCategory
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.customers.models import Customer
from apps.customers.tests.test_customers import customer_post
from apps.delivery.models import Vehicle
from apps.materials.forms import RawMaterialForm
from apps.materials.models import RawMaterial, RawMaterialCategory


class TypedNewChoiceTests(TestCase):
    """The raw material form: choose a category, or type one that is not in the list."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.unit = factories.unit()
        cls.caps = RawMaterialCategory.objects.create(name="Caps")

    def setUp(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))

    def post(self, **changes):
        data = {
            "material_code": "m-9",
            "name": "Shrink wrap",
            "category": "",
            "new_category": "",
            "unit": self.unit.pk,
            "minimum_stock": "0",
            "active": "on",
            **changes,
        }
        return self.client.post(reverse("materials:material_create"), data)

    def test_the_form_has_a_box_for_a_new_category_after_the_dropdown(self):
        response = self.client.get(reverse("materials:material_create"))
        self.assertContains(response, "Or type a new category")
        names = list(response.context["form"].fields)
        self.assertEqual(names[names.index("category") + 1], "new_category")

    def test_a_typed_category_is_added_and_used(self):
        response = self.post(new_category="  Shrink   films ")
        self.assertRedirects(response, reverse("materials:material_list"))
        made = RawMaterialCategory.objects.get(name="Shrink films")
        self.assertEqual(RawMaterial.objects.get(material_code="M-9").category, made)
        self.assertTrue(made.active)
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_id=str(made.pk))
        self.assertEqual(event.details["added_from"], "the raw material form")

    def test_the_page_says_a_category_was_added(self):
        response = self.post(new_category="Shrink films")
        follow = self.client.get(response["Location"])
        self.assertContains(follow, "New material category “Shrink films” added.")

    def test_an_existing_name_is_used_in_any_letter_case_and_nothing_is_added(self):
        self.post(new_category="caps")
        self.assertEqual(RawMaterialCategory.objects.count(), 1)
        self.assertEqual(RawMaterial.objects.get().category, self.caps)

    def test_a_switched_off_name_is_refused(self):
        self.caps.active = False
        self.caps.save()
        response = self.post(new_category="Caps")
        self.assertContains(response, "switched off", status_code=400)
        self.assertFalse(RawMaterial.objects.exists())

    def test_both_a_choice_and_a_typed_name_is_refused(self):
        response = self.post(category=self.caps.pk, new_category="Labels")
        self.assertContains(response, "not both", status_code=400)
        self.assertFalse(RawMaterialCategory.objects.filter(name="Labels").exists())

    def test_neither_is_fine_when_the_category_is_optional(self):
        self.post()
        self.assertIsNone(RawMaterial.objects.get().category)

    def test_nothing_is_added_when_the_rest_of_the_form_is_wrong(self):
        response = self.post(new_category="Shrink films", name="")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(RawMaterialCategory.objects.filter(name="Shrink films").exists())

    def test_someone_who_may_not_add_categories_gets_no_box(self):
        form = RawMaterialForm(can_add_new=set())
        self.assertNotIn("new_category", form.fields)
        self.assertEqual(form.fields["category"].help_text, "")

    def test_editing_a_material_can_move_it_to_a_typed_category(self):
        material = RawMaterial.objects.create(
            material_code="CAP-1", name="Cap", unit=self.unit, category=self.caps
        )
        response = self.client.post(
            reverse("materials:material_update", args=[material.pk]),
            {
                "material_code": material.material_code,
                "name": material.name,
                "category": "",
                "new_category": "Labels",
                "unit": self.unit.pk,
                "minimum_stock": "0",
                "active": "on",
            },
        )
        self.assertRedirects(response, reverse("materials:material_list"))
        material.refresh_from_db()
        self.assertEqual(material.category.name, "Labels")

    def test_the_product_form_takes_a_typed_category_too(self):
        user = make_user("owner", roles.OWNER_ADMIN)
        self.client.force_login(user)
        response = self.client.get(reverse("catalog:product_create"))
        self.assertContains(response, "Or type a new category")
        self.assertFalse(ProductCategory.objects.exists())


class AddLinkTests(TestCase):
    """Beside a dropdown whose record may be missing: a link that adds it and comes back with it chosen."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()

    def test_the_order_form_links_to_adding_a_customer_and_comes_back(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))
        order_form = reverse("sales:order_create")
        page = self.client.get(order_form)
        self.assertContains(page, "Add a new customer")
        link = page.context["form"].fields["customer"].add_link[1]
        self.assertTrue(link.startswith(reverse("customers:customer_create") + "?next="))

        response = self.client.post(link, customer_post([], customer_code="c-77", name="Walk Up"))
        customer = Customer.objects.get(customer_code="C-77")
        self.assertRedirects(response, f"{order_form}?customer={customer.pk}")
        again = self.client.get(f"{order_form}?customer={customer.pk}")
        self.assertEqual(again.context["form"]["customer"].value(), str(customer.pk))

    def test_a_next_address_on_another_site_is_ignored(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))
        for back in ("https://evil.example/steal?customer=", "//evil.example/x?customer="):
            with self.subTest(back=back):
                Customer.objects.filter(customer_code="C-78").delete()
                response = self.client.post(
                    reverse("customers:customer_create") + "?" + urlencode({"next": back}),
                    customer_post([], customer_code="c-78", name="Another"),
                )
                self.assertRedirects(response, reverse("customers:customer_list"))

    def test_someone_who_may_not_add_that_record_sees_no_link(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))
        page = self.client.get(reverse("materials:material_create"))
        self.assertNotContains(page, "Add a new unit")
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        page = self.client.get(reverse("materials:material_create"))
        self.assertContains(page, "Add a new unit")

    def test_the_purchase_form_links_to_adding_a_supplier(self):
        self.client.force_login(make_user("buyer", roles.PURCHASING_OFFICER))
        self.assertContains(self.client.get(reverse("purchases:purchase_create")), "Add a new supplier")

    def test_the_edit_page_comes_back_with_the_new_record_chosen(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        vehicle = Vehicle.objects.create(registration_number="LEB-5", vehicle_type="Van")
        edit = reverse("delivery:vehicle_update", args=[vehicle.pk])
        page = self.client.get(edit)
        link = page.context["form"].fields["owner_employee"].add_link[1]
        self.assertIn(f"next={quote(edit + '?owner_employee=', safe='')}", link)
        employee = factories.employee()
        again = self.client.get(f"{edit}?owner_employee={employee.pk}&vehicle_type=Hacked")
        self.assertEqual(again.context["form"]["owner_employee"].value(), str(employee.pk))
        # Only the boxes that have an add link are filled from the address.
        self.assertEqual(again.context["form"]["vehicle_type"].value(), "Van")

    def test_every_add_link_target_goes_back_to_the_form(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        back = "/app/sales/orders/new/?customer="
        targets = {
            "suppliers:supplier_create": {
                "supplier_code": "sup-9",
                "name": "New Supplier",
                "payment_terms_days": "30",
                "active": "on",
                "items-TOTAL_FORMS": "0",
                "items-INITIAL_FORMS": "0",
            },
            "catalog:unit_create": {
                "name": "Dozen",
                "symbol": "dz",
                "unit_type": "count",
                "decimal_places": "0",
                "active": "on",
            },
        }
        for url_name, data in targets.items():
            with self.subTest(url_name=url_name):
                response = self.client.post(f"{reverse(url_name)}?{urlencode({'next': back})}", data)
                self.assertEqual(
                    response.status_code,
                    302,
                    getattr(response, "context", None) and response.context["form"].errors,
                )
                self.assertRegex(response["Location"], r"^/app/sales/orders/new/\?customer=\d+$")
        # Employees: the add page does not override where it goes next.
        from apps.employees.views import EmployeeCreateView

        self.assertNotIn("get_success_url", vars(EmployeeCreateView))
