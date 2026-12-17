"""The extra buttons under a form: Save and approve, Save and add another."""

from django.test import TestCase
from django.urls import reverse

from apps.expenses.models import Expense, ExpenseStatus, PaymentMode

from .test_expenses import TODAY, ExpenseFixtures


class SaveButtonTests(ExpenseFixtures, TestCase):
    def setUp(self):
        self.client.force_login(self.accountant)

    def post(self, then="", url=None):
        data = {
            "category": self.rent.pk,
            "expense_date": TODAY.isoformat(),
            "description": "Warehouse rent",
            "amount": "30000",
            "payment_mode": PaymentMode.UNPAID,
        }
        if then:
            data["then"] = then
        return self.client.post(url or reverse("expenses:expense_create"), data)

    def test_save_leaves_the_expense_a_draft(self):
        self.post()
        self.assertEqual(Expense.objects.get().status, ExpenseStatus.DRAFT)

    def test_save_and_approve_approves(self):
        response = self.post("approve")
        expense = Expense.objects.get()
        self.assertEqual(expense.status, ExpenseStatus.APPROVED)
        self.assertEqual(expense.approved_by, self.accountant)
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))

    def test_without_the_approve_permission_there_is_no_button_and_nothing_is_approved(self):
        self.accountant.groups.clear()
        permissions = self.accountant.user_permissions
        for codename in ("add_expense", "view_expense"):
            permissions.add(self.permission("expenses", codename))
        page = self.client.get(reverse("expenses:expense_create"))
        self.assertNotContains(page, "Save and approve")
        self.post("approve")
        self.assertEqual(Expense.objects.get().status, ExpenseStatus.DRAFT)

    def test_save_and_add_another_comes_back_to_an_empty_form(self):
        response = self.post("another")
        self.assertRedirects(response, reverse("expenses:expense_create"))
        self.assertEqual(Expense.objects.get().status, ExpenseStatus.DRAFT)

    def test_add_another_is_not_offered_on_edit_or_when_another_form_asked_for_the_record(self):
        url = reverse("expenses:expense_create")
        self.assertContains(self.client.get(url), "Save and add another")
        self.assertNotContains(self.client.get(url + "?next=/app/"), "Save and add another")
        self.post()
        edit = reverse("expenses:expense_update", args=[Expense.objects.get().pk])
        page = self.client.get(edit)
        self.assertNotContains(page, "Save and add another")
        self.assertContains(page, "Save and approve")

    @staticmethod
    def permission(app_label, codename):
        from django.contrib.auth.models import Permission

        return Permission.objects.get(content_type__app_label=app_label, codename=codename)
