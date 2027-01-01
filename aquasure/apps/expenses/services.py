"""Expense approval and payment (SRS FR-062, FR-077, workflow 6.5)."""

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.models import Account
from apps.accounting.posting import post_expense, post_expense_payment
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money
from apps.payments.models import CustomerPayment, PaymentMethod
from apps.route_sales.models import LoadStatus, SalesmanLoad

from .models import Expense, ExpenseCategory, ExpenseStatus, PaymentMode

EXPENSE_PREFIX = "EXP"
# A type of expense typed on the expense form gets a number like this for its code.
EXPENSE_TYPE_PREFIX = "EXT"
# ... and is counted under this account ("Other expenses") until the accountant moves it.
OTHER_EXPENSES_CODE = "6900"
# A salesman spends route cash while the load is out or before its cash is settled.
ROUTE_EXPENSE_LOAD_STATUSES = (LoadStatus.ON_ROUTE, LoadStatus.CHECKED_IN)


class ExpenseError(Exception):
    """An expense action that breaks a business rule; nothing is saved."""


def other_expenses_account() -> Account | None:
    return Account.objects.filter(code=OTHER_EXPENSES_CODE, active=True).first()


def add_expense_type(name: str) -> ExpenseCategory:
    """A new type of expense typed on the expense form, counted under Other expenses.

    The accountant can move it to another account under Types of expense before the expense is
    approved. Call inside the transaction that saves the expense.
    """
    account = other_expenses_account()
    if account is None:
        raise ExpenseError("There is no Other expenses account to count a new type of expense under.")
    return ExpenseCategory.objects.create(
        code=next_document_number(EXPENSE_TYPE_PREFIX), name=name, expense_account=account
    )


def assign_expense_number(expense: Expense) -> None:
    """Give a new expense its number. Call inside the transaction that saves it."""
    if not expense.expense_number:
        expense.expense_number = next_document_number(EXPENSE_PREFIX)


def approved_route_expenses(load: SalesmanLoad) -> Decimal:
    """Approved expenses paid from the load's collected cash; they reduce the cash expected back."""
    total = Expense.objects.filter(
        load=load, payment_mode=PaymentMode.ROUTE_CASH, status=ExpenseStatus.APPROVED
    ).aggregate(total=Sum("amount"))["total"]
    return round_money(total or ZERO)


def route_cash_available(load: SalesmanLoad) -> Decimal:
    """Cash collected on the load's drops not yet spent on approved route expenses."""
    collected = CustomerPayment.objects.filter(drop__load=load, method=PaymentMethod.CASH).aggregate(
        total=Sum("amount")
    )["total"]
    return round_money(collected or ZERO) - approved_route_expenses(load)


def has_draft_route_expenses(load: SalesmanLoad) -> bool:
    return Expense.objects.filter(
        load=load, payment_mode=PaymentMode.ROUTE_CASH, status=ExpenseStatus.DRAFT
    ).exists()


def _locked(expense: Expense) -> Expense:
    # of=("self",): PostgreSQL cannot lock the optional joined rows; the load is locked on its own below.
    return (
        Expense.objects.select_for_update(of=("self",))
        .select_related("category", "paid_from", "load")
        .get(pk=expense.pk)
    )


@transaction.atomic
def approve_expense(expense: Expense, *, user, request=None) -> Expense:
    """Expense it and pay it, or recognise a payable (FR-062: unpaid is never booked as cash paid)."""
    expense = _locked(expense)
    if expense.status != ExpenseStatus.DRAFT:
        raise ExpenseError(
            f"Only draft expenses can be approved; this one is {expense.get_status_display()}."
        )
    if expense.expense_date > timezone.localdate():
        raise ExpenseError("The expense date cannot be in the future.")
    category = expense.category
    if not category.active:
        raise ExpenseError(f"The category {category} is inactive.")
    if expense.payment_mode == PaymentMode.PAID:
        if expense.paid_from is None or not (expense.paid_from.is_cash and expense.paid_from.active):
            raise ExpenseError("Choose the active cash or bank account the expense was paid from.")
    elif expense.payment_mode == PaymentMode.ROUTE_CASH:
        load = SalesmanLoad.objects.select_for_update().get(pk=expense.load_id)
        if not category.allowed_on_route:
            raise ExpenseError(f"{category} expenses cannot be paid from route cash.")
        if load.status not in ROUTE_EXPENSE_LOAD_STATUSES:
            raise ExpenseError(
                f"Route expenses can be approved only while the load is on the route or awaiting cash "
                f"settlement; {load.load_number} is {load.get_status_display().lower()}."
            )
        if expense.expense_date < load.load_date:
            raise ExpenseError("A route expense cannot be dated before its load.")
        available = route_cash_available(load)
        if expense.amount > available:
            raise ExpenseError(
                f"Only PKR {available:,.2f} of collected cash is left on {load.load_number}. A larger "
                "expense was not paid from route cash; record it as paid or payable instead."
            )
    else:
        expense.paid_from = None

    expense.status = ExpenseStatus.APPROVED
    expense.approved_by = user
    expense.approved_at = timezone.now()
    if expense.payment_mode != PaymentMode.UNPAID:
        expense.is_paid = True
        expense.paid_date = expense.expense_date
    expense.save()
    try:
        post_expense(expense, user=user)
    except AccountingError as exc:
        raise ExpenseError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=expense,
        details={"amount": str(expense.amount), "payment": expense.payment_mode},
    )
    return expense


@transaction.atomic
def pay_expense(expense: Expense, *, paid_from, payment_date: date, user, request=None) -> Expense:
    """Pay an approved expense that was recorded as payable. It can be paid only once (FR-056)."""
    expense = _locked(expense)
    if expense.status != ExpenseStatus.APPROVED or expense.payment_mode != PaymentMode.UNPAID:
        raise ExpenseError("Only approved expenses recorded as payable can be paid here.")
    if expense.is_paid:
        raise ExpenseError(f"{expense.expense_number} has already been paid.")
    if not (paid_from.is_cash and paid_from.active):
        raise ExpenseError("Choose an active cash or bank account to pay from.")
    if payment_date > timezone.localdate() or payment_date < expense.expense_date:
        raise ExpenseError("The payment date must be between the expense date and today.")
    expense.is_paid = True
    expense.paid_from = paid_from
    expense.paid_date = payment_date
    expense.save(update_fields=["is_paid", "paid_from", "paid_date", "updated_at"])
    try:
        post_expense_payment(expense, user=user)
    except AccountingError as exc:
        raise ExpenseError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=expense,
        details={"event": "paid", "amount": str(expense.amount), "paid_from": paid_from.code},
    )
    return expense


@transaction.atomic
def cancel_expense(expense: Expense, *, user, reason: str, request=None) -> Expense:
    expense = _locked(expense)
    if expense.status != ExpenseStatus.DRAFT:
        raise ExpenseError(
            "Only draft expenses can be cancelled. Approved expenses are corrected by the accountant."
        )
    if not reason.strip():
        raise ExpenseError("Give the reason for cancelling.")
    expense.status = ExpenseStatus.CANCELLED
    expense.cancelled_by = user
    expense.cancelled_at = timezone.now()
    expense.cancel_reason = reason.strip()[:500]
    expense.save(update_fields=["status", "cancelled_by", "cancelled_at", "cancel_reason", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED,
        actor=user,
        request=request,
        obj=expense,
        details={"reason": reason},
    )
    return expense
