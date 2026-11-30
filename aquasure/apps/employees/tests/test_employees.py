from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User
from apps.core.tests.helpers import make_user, sync_roles
from apps.employees.models import Employee, EmploymentStatus


class EmployeeViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.linked_user = User.objects.create_user("linked", password="x-long-password-1")
        cls.free_user = User.objects.create_user("free", password="x-long-password-1")
        cls.disabled_user = User.objects.create_user(
            "disabled", password="x-long-password-1", is_active=False
        )
        Employee.objects.create(employee_code="E-1", full_name="Linked Person", user=cls.linked_user)
        Employee.objects.create(
            employee_code="E-2", full_name="Former Person", employment_status=EmploymentStatus.RESIGNED
        )

    def setUp(self):
        self.client.force_login(make_user("hr", roles.HR_PAYROLL))

    def test_user_choices_are_active_unlinked_accounts(self):
        form = self.client.get(reverse("employees:employee_create")).context["form"]
        choices = set(form.fields["user"].queryset)
        self.assertIn(self.free_user, choices)
        self.assertNotIn(self.linked_user, choices)
        self.assertNotIn(self.disabled_user, choices)

    def test_create_employee(self):
        response = self.client.post(
            reverse("employees:employee_create"),
            {
                "employee_code": "e-10",
                "full_name": "New Driver",
                "designation": "Driver",
                "department": "Delivery",
                "phone": "0300 7654321",
                "email": "",
                "joining_date": "2026-11-01",
                "employment_status": "active",
                "user": str(self.free_user.pk),
            },
        )
        self.assertRedirects(response, reverse("employees:employee_list"))
        employee = Employee.objects.get(employee_code="E-10")
        self.assertEqual(employee.user, self.free_user)

    def test_list_shows_working_employees_by_default(self):
        response = self.client.get(reverse("employees:employee_list"))
        self.assertContains(response, "Linked Person")
        self.assertNotContains(response, "Former Person")
        response = self.client.get(reverse("employees:employee_list"), {"status": "resigned"})
        self.assertContains(response, "Former Person")
