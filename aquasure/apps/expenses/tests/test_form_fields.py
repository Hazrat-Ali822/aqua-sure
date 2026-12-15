"""The Record expense form: no Paid to box, and the payment boxes show only when needed."""

from django.test import TestCase
from django.urls import reverse

from apps.expenses.forms import ExpenseForm
from apps.expenses.models import Expense, PaymentMode

from .test_expenses import TODAY, ExpenseFixtures


class RecordExpenseFormTests(ExpenseFixtures, TestCase):
    def setUp(self):
        self.client.force_login(self.accountant)

    def test_there_is_no_paid_to_box(self):
        self.assertNotIn("payee", ExpenseForm().fields)
        page = self.client.get(reverse("expenses:expense_create"))
        self.assertNotContains(page, "Paid to")
        self.assertNotContains(page, 'name="payee"')

    def test_an_expense_is_saved_without_paid_to(self):
        response = self.client.post(
            reverse("expenses:expense_create"),
            {
                "category": self.rent.pk,
                "expense_date": TODAY.isoformat(),
                "description": "Warehouse rent",
                "amount": "30000",
                "payment_mode": PaymentMode.UNPAID,
            },
        )
        expense = Expense.objects.get()
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertEqual(expense.payee, "")
        self.assertNotContains(self.client.get(response.url), "Payee")

    def test_an_expense_that_already_has_a_payee_still_shows_it(self):
        expense = self.expense()
        expense.payee = "Landlord"
        expense.save(update_fields=["payee"])
        page = self.client.get(reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertContains(page, "Payee")
        self.assertContains(page, "Landlord")

    def test_paid_from_and_load_are_marked_to_show_only_when_needed(self):
        page = self.client.get(reverse("expenses:expense_create"))
        html = page.content.decode()
        self.assertIn('data-show-when="payment_mode:paid"', html)
        self.assertIn('data-show-when="payment_mode:route_cash"', html)
        self.assertEqual(html.count("data-show-when="), 2)
        self.assertEqual(ExpenseForm().fields["paid_from"].show_when, "payment_mode:paid")
