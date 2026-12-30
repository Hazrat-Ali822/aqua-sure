"""Expenses (FR-062, workflow 6.5) and route expenses in the cash settlement (FR-077, SRS 6.6)."""

import uuid
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import Account, JournalEntry
from apps.accounting.reconciliation import run_checks
from apps.accounting.services import account_for, balance, source_key
from apps.accounts.roles import ACCOUNTANT, AUDITOR, SALESMAN
from apps.audit.models import AuditEvent
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.expenses.forms import ExpenseForm
from apps.expenses.models import Expense, ExpenseCategory, ExpenseStatus, PaymentMode
from apps.expenses.services import (
    ExpenseError,
    approve_expense,
    assign_expense_number,
    cancel_expense,
    pay_expense,
)
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput
from apps.route_sales.models import EmployeeShortage, SalesmanLoad, ShortageType
from apps.route_sales.services import (
    DropLine,
    IssueLine,
    ReturnCount,
    RouteError,
    accept_load,
    assign_load_number,
    check_in_load,
    issue_stock,
    post_drop,
    settle_cash,
)
from apps.sales.services import InvoiceLine, post_counter_sale

D = Decimal
TODAY = timezone.localdate()


def entry_lines(document, event=""):
    entry = JournalEntry.objects.get(posting_key=source_key(document, event))
    return {
        (line.account.code, "Dr" if line.debit else "Cr"): line.debit or line.credit
        for line in entry.lines.select_related("account")
    }


def assert_reconciled(test):
    test.assertEqual([check.name for check in run_checks() if not check.ok], [])


class ExpenseFixtures:
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.fuel = ExpenseCategory.objects.create(
            code="FUEL", name="Fuel", expense_account=Account.objects.get(code="6300"), allowed_on_route=True
        )
        cls.rent = ExpenseCategory.objects.create(
            code="RENT", name="Rent", expense_account=Account.objects.get(code="6600")
        )

    def expense(self, amount="1500", *, category=None, mode=PaymentMode.PAID, paid_from=None, load=None):
        expense = Expense(
            category=category or self.fuel,
            expense_date=TODAY,
            description="Diesel",
            amount=D(amount),
            payment_mode=mode,
            paid_from=paid_from or (account_for("cash_in_hand") if mode == PaymentMode.PAID else None),
            load=load,
            created_by=self.accountant,
        )
        with transaction.atomic():
            assign_expense_number(expense)
            expense.save()
        return expense


class ExpenseTests(ExpenseFixtures, TestCase):
    def test_draft_posts_nothing_and_approval_pays_from_cash(self):
        expense = self.expense()
        self.assertEqual(expense.expense_number, "EXP-000001")
        self.assertFalse(JournalEntry.objects.exists())
        approve_expense(expense, user=self.accountant)
        expense.refresh_from_db()
        self.assertEqual((expense.status, expense.is_paid), (ExpenseStatus.APPROVED, True))
        self.assertEqual(entry_lines(expense), {("6300", "Dr"): D("1500"), ("1100", "Cr"): D("1500")})
        assert_reconciled(self)

    def test_unpaid_expense_is_a_payable_until_paid_once(self):
        """FR-062: an unpaid expense is never recorded as cash paid."""
        expense = self.expense("40000", category=self.rent, mode=PaymentMode.UNPAID)
        approve_expense(expense, user=self.accountant)
        self.assertEqual(entry_lines(expense), {("6600", "Dr"): D("40000"), ("2110", "Cr"): D("40000")})
        self.assertEqual(balance("cash_in_hand"), D("0"))
        self.assertEqual(balance("expenses_payable"), D("40000"))
        assert_reconciled(self)
        pay_expense(expense, paid_from=account_for("bank"), payment_date=TODAY, user=self.accountant)
        self.assertEqual(
            entry_lines(expense, "payment"), {("2110", "Dr"): D("40000"), ("1110", "Cr"): D("40000")}
        )
        self.assertEqual(balance("expenses_payable"), D("0"))
        with self.assertRaisesMessage(ExpenseError, "already been paid"):
            pay_expense(expense, paid_from=account_for("bank"), payment_date=TODAY, user=self.accountant)
        assert_reconciled(self)

    def test_only_drafts_are_approved_or_cancelled(self):
        expense = self.expense()
        cancel_expense(expense, user=self.accountant, reason="Duplicate")
        with self.assertRaisesMessage(ExpenseError, "Only draft"):
            approve_expense(expense, user=self.accountant)
        approved = self.expense()
        approve_expense(approved, user=self.accountant)
        with self.assertRaisesMessage(ExpenseError, "Only draft"):
            cancel_expense(approved, user=self.accountant, reason="Changed mind")

    def test_route_cash_needs_an_allowed_category_and_a_load_on_route(self):
        salesman = factories.employee()
        main = factories.warehouse()
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=salesman,
            vehicle_location=factories.vehicle_location(),
            source_warehouse=main,
            created_by=self.accountant,
        )
        with transaction.atomic():
            assign_load_number(load)
            load.save()
        with self.assertRaisesMessage(ExpenseError, "cannot be paid from route cash"):
            approve_expense(
                self.expense(category=self.rent, mode=PaymentMode.ROUTE_CASH, load=load), user=self.accountant
            )
        with self.assertRaisesMessage(ExpenseError, "on the route"):
            approve_expense(self.expense(mode=PaymentMode.ROUTE_CASH, load=load), user=self.accountant)


class RouteCashExampleTests(ExpenseFixtures, TestCase):
    """SRS 6.6 cash example and AT-17: an approved fuel expense paid from collected cash."""

    def test_expected_cash_is_collections_less_route_expenses(self):
        salesman_user = factories.user("salesman")
        salesman = factories.employee("EMP-S1", "Route Salesman", user=salesman_user)
        main = factories.warehouse()
        bottle = factories.returnable_variant()
        factories.price(bottle, "100.00")
        post_adjustment(
            warehouse=main,
            lines=[StockLine(bottle, qty_in=D("400"), unit_cost=D("40"))],
            user=self.accountant,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        shop = factories.customer("SHOP", "Shop", credit_limit=D("50000"))
        office = factories.customer("OFFICE", "Office", credit_limit=D("50000"))
        # An earlier credit invoice the salesman collects on the route.
        post_counter_sale(
            customer=office,
            warehouse=main,
            lines=[InvoiceLine(bottle, D("120"))],
            invoice_date=TODAY,
            user=self.accountant,
            payment=None,
            submission_key=uuid.uuid4(),
        )
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=salesman,
            vehicle_location=factories.vehicle_location(),
            source_warehouse=main,
            created_by=self.accountant,
        )
        with transaction.atomic():
            assign_load_number(load)
            load.save()
        issue_stock(load, lines=[IssueLine(bottle, D("260"))], user=self.accountant)
        accept_load(load, user=salesman_user)

        def drop(customer, delivered, cash):
            return post_drop(
                load,
                customer=customer,
                lines=[DropLine(bottle, D(delivered), D("0"), D("0"))] if delivered else [],
                payment=PaymentInput(D(cash), PaymentMethod.CASH),
                receiver_name="Receiver",
                user=salesman_user,
                submission_key=uuid.uuid4(),
            )

        drop(shop, "255", "25500")  # cash sales
        drop(office, "0", "12000")  # collection of the earlier balance
        too_much = self.expense("40000", mode=PaymentMode.ROUTE_CASH, load=load)
        with self.assertRaisesMessage(ExpenseError, "of collected cash is left"):
            approve_expense(too_much, user=self.accountant)
        cancel_expense(too_much, user=self.accountant, reason="Entered wrongly")
        fuel = self.expense("1500", mode=PaymentMode.ROUTE_CASH, load=load)
        approve_expense(fuel, user=self.accountant)
        self.assertEqual(entry_lines(fuel), {("6300", "Dr"): D("1500"), ("1130", "Cr"): D("1500")})
        self.assertEqual(balance("salesman_cash", party=salesman), D("36000"))
        assert_reconciled(self)

        item = load.items.get()
        check_in_load(load, counts={item.pk: ReturnCount(D("5"))}, container_counts={}, user=self.accountant)
        draft = self.expense("200", mode=PaymentMode.ROUTE_CASH, load=load)
        with self.assertRaisesMessage(RouteError, "draft route expenses"):
            settle_cash(load, cash_handed_over=D("35500"), user=self.accountant)
        cancel_expense(draft, user=self.accountant, reason="Not spent")

        settlement = settle_cash(load, cash_handed_over=D("35500"), user=self.accountant)
        self.assertEqual(settlement.route_expenses, D("1500"))
        self.assertEqual(settlement.cash_difference, D("-500"))
        self.assertEqual(EmployeeShortage.objects.get(shortage_type=ShortageType.CASH).amount, D("500"))
        self.assertEqual(balance("salesman_cash", party=salesman), D("0"))
        self.assertEqual(balance("employee_shortages", party=salesman), D("500"))
        assert_reconciled(self)

        with self.assertRaisesMessage(ExpenseError, "on the route"):
            approve_expense(self.expense("100", mode=PaymentMode.ROUTE_CASH, load=load), user=self.accountant)


class ExpenseViewTests(ExpenseFixtures, TestCase):
    def test_record_approve_and_pay_on_screen(self):
        self.client.force_login(self.accountant)
        response = self.client.post(
            reverse("expenses:expense_create"),
            {
                "category": self.rent.pk,
                "expense_date": TODAY.isoformat(),
                "description": "Warehouse rent",
                "payee": "Landlord",
                "amount": "30000",
                "payment_mode": PaymentMode.UNPAID,
                "paid_from": account_for("cash_in_hand").pk,
                "load": "",
                "receipt_reference": "R-11",
            },
        )
        expense = Expense.objects.get()
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertIsNone(expense.paid_from)
        draft = self.client.get(reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertEqual([s.state for s in draft.context["flow_steps"]], ["done", "now", "later"])
        self.client.post(reverse("expenses:expense_approve", args=[expense.pk]))
        approved = self.client.get(reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertContains(approved, "Approved, payable")
        self.assertEqual([s.state for s in approved.context["flow_steps"]], ["done", "done", "now"])
        self.assertContains(approved, "Fill in the Pay form below when you pay it.")
        self.assertContains(approved, 'id="pay-expense"')
        self.client.post(
            reverse("expenses:expense_pay", args=[expense.pk]),
            {"paid_from": account_for("bank").pk, "payment_date": TODAY.isoformat()},
        )
        expense.refresh_from_db()
        self.assertTrue(expense.is_paid)
        paid = self.client.get(reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertEqual([s.state for s in paid.context["flow_steps"]], ["done", "done", "done"])
        edit = self.client.get(reverse("expenses:expense_update", args=[expense.pk]))
        self.assertRedirects(edit, reverse("expenses:expense_detail", args=[expense.pk]))

    def test_paid_expense_needs_an_account_and_route_needs_a_load(self):
        self.client.force_login(self.accountant)
        data = {
            "category": self.fuel.pk,
            "expense_date": TODAY.isoformat(),
            "description": "Diesel",
            "payee": "",
            "amount": "1000",
            "payment_mode": PaymentMode.PAID,
            "paid_from": "",
            "load": "",
            "receipt_reference": "",
        }
        self.assertEqual(self.client.post(reverse("expenses:expense_create"), data).status_code, 400)
        data["payment_mode"] = PaymentMode.ROUTE_CASH
        self.assertEqual(self.client.post(reverse("expenses:expense_create"), data).status_code, 400)
        self.assertFalse(Expense.objects.exists())

    def test_permissions(self):
        auditor = make_user("auditor", AUDITOR)
        salesman = make_user("salesman", SALESMAN)
        expense = self.expense()
        self.client.force_login(auditor)
        self.assertEqual(self.client.get(reverse("expenses:expense_list")).status_code, 200)
        self.assertEqual(
            self.client.post(reverse("expenses:expense_approve", args=[expense.pk])).status_code, 403
        )
        self.client.force_login(salesman)
        self.assertEqual(self.client.get(reverse("expenses:expense_list")).status_code, 403)

    def test_edit_saved_after_an_approval_does_not_undo_it(self):
        """Review finding: a form loaded before the approval must not write the expense back to draft."""
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory

        from apps.expenses.forms import ExpenseForm
        from apps.expenses.views import ExpenseUpdateView

        expense = self.expense()
        stale = Expense.objects.get(pk=expense.pk)
        approve_expense(expense, user=self.accountant)
        request = RequestFactory().post("/")
        request.user = self.accountant
        request.session = {}
        request._messages = FallbackStorage(request)
        view = ExpenseUpdateView()
        view.setup(request, pk=expense.pk)
        view.object = stale
        view.before = {}
        form = ExpenseForm(
            data={
                "category": self.fuel.pk,
                "expense_date": TODAY.isoformat(),
                "description": "Changed",
                "payee": "",
                "amount": "9999",
                "payment_mode": PaymentMode.PAID,
                "paid_from": account_for("cash_in_hand").pk,
                "load": "",
                "receipt_reference": "",
            },
            instance=stale,
        )
        self.assertTrue(form.is_valid(), form.errors)
        response = view.save_all(form, None)
        self.assertEqual(response.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual((expense.status, expense.amount), (ExpenseStatus.APPROVED, D("1500")))


class NewExpenseTypeTests(ExpenseFixtures, TestCase):
    """A kind of expense that is not in the list can be typed on the expense form."""

    def setUp(self):
        self.client.force_login(self.accountant)

    def post(self, **changes):
        data = {
            "category": "",
            "new_category": "",
            "expense_date": TODAY.isoformat(),
            "description": "Bank charges for the month",
            "payee": "The bank",
            "amount": "850",
            "payment_mode": PaymentMode.PAID,
            "paid_from": account_for("cash_in_hand").pk,
            "load": "",
            "receipt_reference": "",
            **changes,
        }
        return self.client.post(reverse("expenses:expense_create"), data)

    def test_the_form_offers_the_list_and_a_box_for_a_new_type(self):
        response = self.client.get(reverse("expenses:expense_create"))
        self.assertContains(response, "Or type a new type of expense")
        self.assertContains(response, "counted under Other expenses")

    def test_the_list_pages_call_them_types_of_expense(self):
        listing = self.client.get(reverse("expenses:expense_list"))
        self.assertContains(listing, "Types of expense")
        self.assertNotContains(listing, "Categories")
        types = self.client.get(reverse("expenses:category_list"))
        self.assertContains(types, "Types of expense")
        self.assertContains(types, "New type of expense")
        self.assertNotContains(types, "New expense category")
        form = self.client.get(reverse("expenses:category_create"))
        self.assertContains(form, "New type of expense")

    def test_a_typed_type_is_added_and_used_for_the_expense(self):
        response = self.post(new_category="  Bank   charges ")
        expense = Expense.objects.get()
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))
        made = ExpenseCategory.objects.get(name="Bank charges")
        self.assertEqual(expense.category, made)
        self.assertEqual(made.code, "EXT-000001")
        self.assertEqual(made.expense_account.code, "6900")
        self.assertTrue(made.active)
        self.assertFalse(made.allowed_on_route)
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_id=str(made.pk))
        self.assertEqual(event.details["added_from"], "the expense form")
        # Approving it counts the money under Other expenses.
        approve_expense(expense, user=self.accountant)
        self.assertEqual(entry_lines(expense), {("6900", "Dr"): D("850"), ("1100", "Cr"): D("850")})
        assert_reconciled(self)

    def test_the_new_type_is_offered_the_next_time(self):
        self.post(new_category="Bank charges")
        response = self.client.get(reverse("expenses:expense_create"))
        self.assertContains(response, "Bank charges")

    def test_a_name_already_in_the_list_is_reused_not_added_again(self):
        before = ExpenseCategory.objects.count()
        self.post(new_category="rent")
        self.assertEqual(ExpenseCategory.objects.count(), before)
        self.assertEqual(Expense.objects.get().category, self.rent)

    def test_the_list_choice_still_works_without_typing(self):
        self.post(category=self.rent.pk)
        self.assertEqual(Expense.objects.get().category, self.rent)

    def test_one_or_the_other_but_not_both_and_not_neither(self):
        both = self.post(category=self.rent.pk, new_category="Bank charges")
        self.assertContains(both, "not both", status_code=400)
        neither = self.post()
        self.assertContains(neither, "Choose a type of expense, or type a new one.", status_code=400)
        self.assertFalse(Expense.objects.exists())
        self.assertFalse(ExpenseCategory.objects.filter(name="Bank charges").exists())

    def test_a_switched_off_type_is_not_brought_back_by_typing_it(self):
        self.rent.active = False
        self.rent.save()
        response = self.post(new_category="Rent")
        self.assertContains(response, "switched off", status_code=400)
        self.assertFalse(Expense.objects.exists())

    def test_a_new_type_cannot_be_paid_from_route_cash(self):
        response = self.post(new_category="Bank charges", payment_mode=PaymentMode.ROUTE_CASH)
        self.assertContains(response, "until the accountant allows it", status_code=400)
        self.assertFalse(ExpenseCategory.objects.filter(name="Bank charges").exists())

    def test_nothing_is_added_when_the_rest_of_the_form_is_wrong(self):
        response = self.post(new_category="Bank charges", amount="")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ExpenseCategory.objects.filter(name="Bank charges").exists())

    def test_without_the_other_expenses_account_a_type_cannot_be_typed(self):
        Account.objects.filter(code="6900").update(active=False)
        response = self.post(new_category="Bank charges")
        self.assertContains(response, "cannot be added yet", status_code=400)
        self.assertFalse(Expense.objects.exists())

    def test_a_person_who_may_not_add_types_only_gets_the_list(self):
        form = ExpenseForm(can_add_type=False)
        self.assertNotIn("new_category", form.fields)
        self.assertTrue(form.fields["category"].required)

    def test_editing_a_draft_can_move_it_to_a_new_type(self):
        expense = self.expense()
        response = self.client.post(
            reverse("expenses:expense_update", args=[expense.pk]),
            {
                "category": "",
                "new_category": "Generator service",
                "expense_date": TODAY.isoformat(),
                "description": "Diesel",
                "payee": "",
                "amount": "1500",
                "payment_mode": PaymentMode.PAID,
                "paid_from": account_for("cash_in_hand").pk,
                "load": "",
                "receipt_reference": "",
            },
        )
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))
        expense.refresh_from_db()
        self.assertEqual(expense.category.name, "Generator service")
