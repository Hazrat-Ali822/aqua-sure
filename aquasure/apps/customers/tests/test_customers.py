from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.audit.models import AuditEvent
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.customers.models import Customer, CustomerAddress
from apps.employees.models import Employee, EmploymentStatus


def customer_post(addresses, *, initial=0, **overrides):
    data = {
        "customer_code": "c-100",
        "name": "Test Clinic",
        "customer_type": "Office or business",
        "price_type": "retail",
        "phone": "0300 1234567",
        "email": "",
        "credit_limit": "5000.00",
        "payment_terms_days": "7",
        "assigned_salesman": "",
        "active": "on",
    }
    data.update(overrides)
    data.update(formset_data(addresses, initial=initial))
    return data


class CustomerViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.salesman = Employee.objects.create(employee_code="E-1", full_name="Working Salesman")
        cls.former = Employee.objects.create(
            employee_code="E-2", full_name="Former Salesman", employment_status=EmploymentStatus.RESIGNED
        )

    def setUp(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))
        self.url = reverse("customers:customer_create")

    def test_list_filters_apply_on_their_own(self):
        response = self.client.get(reverse("customers:customer_list"))
        # app.js applies the filters of a data-auto-submit form and hides its button.
        self.assertContains(response, 'role="search" data-auto-submit>')

    def test_create_customer_with_default_address(self):
        response = self.client.post(
            self.url,
            customer_post(
                [
                    {
                        "label": "Clinic",
                        "address": "1 Test Road",
                        "area": "Block A",
                        "city": "Test City",
                        "is_default": "on",
                    }
                ],
                assigned_salesman=str(self.salesman.pk),
            ),
        )
        self.assertRedirects(response, reverse("customers:customer_list"))
        customer = Customer.objects.get(customer_code="C-100")
        self.assertEqual(customer.assigned_salesman, self.salesman)
        self.assertTrue(customer.addresses.get().is_default)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.RECORD_CREATED).exists())

    def test_two_default_addresses_are_rejected(self):
        rows = [
            {"label": "A", "address": "1 Road", "is_default": "on"},
            {"label": "B", "address": "2 Road", "is_default": "on"},
        ]
        response = self.client.post(self.url, customer_post(rows))
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "only one address as the default", status_code=400)
        self.assertFalse(Customer.objects.exists())

    def test_default_can_move_between_addresses_in_one_save(self):
        customer = Customer.objects.create(customer_code="C-100", name="Test Clinic")
        first = CustomerAddress.objects.create(
            customer=customer, label="A", address="1 Road", is_default=True
        )
        second = CustomerAddress.objects.create(customer=customer, label="B", address="2 Road")
        rows = [
            {"id": str(first.pk), "label": "A", "address": "1 Road"},
            {"id": str(second.pk), "label": "B", "address": "2 Road", "is_default": "on"},
            {},
        ]
        response = self.client.post(
            reverse("customers:customer_update", args=[customer.pk]), customer_post(rows, initial=2)
        )
        self.assertRedirects(response, reverse("customers:customer_list"))
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_negative_credit_limit_and_bad_phone_are_rejected(self):
        response = self.client.post(self.url, customer_post([], credit_limit="-1", phone="call me"))
        self.assertEqual(response.status_code, 400)
        form = response.context["form"]
        self.assertIn("credit_limit", form.errors)
        self.assertIn("phone", form.errors)

    def test_former_employees_cannot_be_assigned(self):
        response = self.client.get(self.url)
        choices = list(response.context["form"].fields["assigned_salesman"].queryset)
        self.assertIn(self.salesman, choices)
        self.assertNotIn(self.former, choices)
        response = self.client.post(self.url, customer_post([], assigned_salesman=str(self.former.pk)))
        self.assertEqual(response.status_code, 400)

    def test_search_by_area_returns_each_customer_once(self):
        customer = Customer.objects.create(customer_code="C-200", name="Searchable")
        CustomerAddress.objects.create(customer=customer, label="A", address="1 Road", area="Gulberg")
        CustomerAddress.objects.create(customer=customer, label="B", address="2 Road", area="Gulberg III")
        response = self.client.get(reverse("customers:customer_list"), {"q": "gulberg"})
        self.assertEqual([row["object"] for row in response.context["rows"]], [customer])

    def test_inactive_customers_are_hidden_by_default(self):
        Customer.objects.create(customer_code="C-300", name="Old Customer", active=False)
        response = self.client.get(reverse("customers:customer_list"))
        self.assertNotContains(response, "Old Customer")
        response = self.client.get(reverse("customers:customer_list"), {"status": "all"})
        self.assertContains(response, "Old Customer")


class AddressSuggestionTests(TestCase):
    """The address boxes offer what is already saved and still take anything typed."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        first = Customer.objects.create(customer_code="C-1", name="First")
        second = Customer.objects.create(customer_code="C-2", name="Second")
        CustomerAddress.objects.create(
            customer=first, label="Home", address="12 Canal Road", area="Gulberg", city="Lahore"
        )
        CustomerAddress.objects.create(
            customer=first, label="Shop", address="3 Main Market", area="Gulberg", city="Lahore"
        )
        CustomerAddress.objects.create(
            customer=second, label="Home", address="9 Lake View", area="Johar Town", city="Lahore"
        )
        CustomerAddress.objects.create(customer=second, label="Other", address="1 Blank Lane")
        cls.first = first

    def setUp(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))

    def test_the_form_offers_saved_areas_cities_and_addresses_most_used_first_then_by_name(self):
        response = self.client.get(reverse("customers:customer_create"))
        suggestions = response.context["suggestions"]
        self.assertEqual(
            {name: suggestions[name] for name in ("address-lines", "address-areas", "address-cities")},
            {
                "address-lines": ["1 Blank Lane", "12 Canal Road", "3 Main Market", "9 Lake View"],
                "address-areas": ["Gulberg", "Johar Town"],
                "address-cities": ["Lahore"],
            },
        )
        # Blank areas and cities are not offered, and a list is printed once however many rows use it.
        for list_id in ("address-lines", "address-areas", "address-cities"):
            self.assertContains(response, f'<datalist id="{list_id}">', count=1)
        self.assertContains(response, '<option value="Johar Town">')

    def test_each_box_is_tied_to_its_list_in_every_row_including_the_one_added_later(self):
        response = self.client.get(reverse("customers:customer_update", args=[self.first.pk]))
        for list_id in ("address-lines", "address-areas", "address-cities"):
            # Two saved rows, one empty row, and the copy the "Add another" button makes.
            self.assertContains(response, f'list="{list_id}"', count=4)
        self.assertContains(response, "Type it, or start typing to pick one already saved.")

    def test_a_new_area_that_is_not_in_the_list_is_saved_as_typed(self):
        row = {"label": "New", "address": "77 Brand New Street", "area": "Brand New Area", "city": "Multan"}
        response = self.client.post(
            reverse("customers:customer_create"), customer_post([row], customer_code="c-9")
        )
        self.assertRedirects(response, reverse("customers:customer_list"))
        saved = CustomerAddress.objects.get(customer__customer_code="C-9")
        self.assertEqual(
            (saved.address, saved.area, saved.city), (row["address"], "Brand New Area", "Multan")
        )
        # Next time it is one of the suggestions.
        again = self.client.get(reverse("customers:customer_create"))
        self.assertIn("Brand New Area", again.context["suggestions"]["address-areas"])

    def test_customers_are_found_by_a_word_of_the_street_address(self):
        response = self.client.get(reverse("customers:customer_list"), {"q": "canal"})
        self.assertEqual([row["object"] for row in response.context["rows"]], [self.first])
