"""Receipts, allocation and customer balances (SRS FR-034, FR-035, FR-037; AT-04, AT-05).

Every posting that touches a customer's receivables locks the customer row first, then the
credit document, then the invoices in key order. Concurrent postings for one customer therefore
run one at a time and cannot deadlock.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.accounting.posting import post_customer_payment, post_supplier_payment
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money
from apps.customers.models import Customer
from apps.sales.models import SalesInvoice, SalesReturn

from .models import CustomerPayment, PaymentAllocation, PaymentMethod, SupplierPayment

SUPPLIER_PAYMENT_PREFIX = "SP"
PAYMENT_PREFIX = "RCT"


class PaymentError(Exception):
    """A payment or allocation that breaks a business rule; nothing is saved."""


@dataclass(frozen=True)
class PaymentInput:
    amount: Decimal
    method: str
    reference: str = ""


def lock_customer(customer: Customer) -> Customer:
    return Customer.objects.select_for_update().get(pk=customer.pk)


def open_invoices(customer: Customer):
    """Invoices with something still to pay, oldest due first."""
    return SalesInvoice.objects.filter(customer=customer, settled_amount__lt=F("total")).order_by(
        "due_date", "invoice_date", "id"
    )


def _sum_difference(queryset, total_field: str, applied_field: str) -> Decimal:
    value = queryset.aggregate(value=Sum(F(total_field) - F(applied_field)))["value"]
    return round_money(value or ZERO)


def customer_balance(customer: Customer) -> Decimal:
    """What the customer owes: open invoice balances less unapplied receipts and return credits.

    A negative balance means the customer is in credit.
    """
    owed = _sum_difference(SalesInvoice.objects.filter(customer=customer), "total", "settled_amount")
    unapplied_payments = _sum_difference(
        CustomerPayment.objects.filter(customer=customer), "amount", "allocated_amount"
    )
    unapplied_returns = _sum_difference(
        SalesReturn.objects.filter(customer=customer), "credit_amount", "allocated_amount"
    )
    return owed - unapplied_payments - unapplied_returns


def check_credit(customer: Customer, *, increase: Decimal) -> None:
    """Block a sale that would take the customer over the credit limit (FR-037, FR-071).

    The caller must hold the customer row lock, so concurrent sales are checked one at a time.
    A sale that does not raise the balance (it is paid in full) is always allowed.
    """
    if increase <= 0:
        return
    after = customer_balance(customer) + increase
    limit = customer.credit_limit
    if after > limit:
        raise PaymentError(
            f"Credit limit exceeded for {customer.name}: the balance would be PKR {after:,.2f} against a "
            f"limit of PKR {limit:,.2f}. Collect at least PKR {after - limit:,.2f} now, or ask the owner "
            "to review the credit limit."
        )


def _lock_credit(credit):
    if isinstance(credit, CustomerPayment):
        return CustomerPayment.objects.select_for_update().get(pk=credit.pk), "payment"
    if isinstance(credit, SalesReturn):
        return SalesReturn.objects.select_for_update().get(pk=credit.pk), "sales_return"
    raise TypeError("Only customer payments and sales-return credits can be allocated.")


@transaction.atomic
def allocate(
    credit, allocations, *, user, request=None, record: bool = True, expected_allocated: Decimal | None = None
) -> list[PaymentAllocation]:
    """Apply the unapplied part of a payment or return credit to open invoices of the same customer.

    ``allocations`` is a list of ``(invoice, amount)``. The sum may not exceed what is unapplied,
    and no invoice may receive more than its balance. A form passes ``expected_allocated``, the
    amount already applied when it was shown, so a repeated or stale submission applies nothing.
    """
    lock_customer(credit.customer)
    credit, source_field = _lock_credit(credit)
    if expected_allocated is not None and credit.allocated_amount != expected_allocated:
        raise PaymentError(f"{credit} changed since this form was opened. Review the amounts and try again.")
    requested = [(invoice, round_money(amount)) for invoice, amount in allocations if amount]
    if not requested:
        raise PaymentError("Enter an amount for at least one invoice.")
    if any(amount < 0 for _, amount in requested):
        raise PaymentError("Allocated amounts cannot be negative.")
    invoice_ids = [invoice.pk for invoice, _ in requested]
    if len(set(invoice_ids)) != len(invoice_ids):
        raise PaymentError("Each invoice can appear only once.")
    total = sum((amount for _, amount in requested), ZERO)
    if total > credit.unapplied_amount:
        raise PaymentError(f"Only PKR {credit.unapplied_amount:,.2f} of {credit} is still unapplied.")
    invoices = {
        invoice.pk: invoice
        for invoice in SalesInvoice.objects.select_for_update().filter(pk__in=invoice_ids).order_by("pk")
    }
    created = []
    for requested_invoice, amount in requested:
        invoice = invoices[requested_invoice.pk]
        if invoice.customer_id != credit.customer_id:
            raise PaymentError(f"{invoice.invoice_number} belongs to another customer.")
        if amount > invoice.balance_due:
            raise PaymentError(
                f"{invoice.invoice_number} has only PKR {invoice.balance_due:,.2f} outstanding."
            )
        invoice.settled_amount += amount
        invoice.save(update_fields=["settled_amount", "updated_at"])
        created.append(
            PaymentAllocation.objects.create(
                invoice=invoice, amount=amount, allocated_by=user, **{source_field: credit}
            )
        )
    credit.allocated_amount += total
    credit.save(update_fields=["allocated_amount", "updated_at"])
    if record:
        record_event(
            AuditEvent.Action.RECORD_UPDATED,
            actor=user,
            request=request,
            obj=credit,
            details={
                "allocated": {invoices[inv.pk].invoice_number: str(amount) for inv, amount in requested}
            },
        )
    return created


def oldest_first_plan(
    customer: Customer, amount: Decimal, first_invoice=None
) -> list[tuple[SalesInvoice, Decimal]]:
    """Spread ``amount`` over open invoices: ``first_invoice`` first, then the oldest due."""
    candidates = list(open_invoices(customer))
    if first_invoice is not None:
        candidates = [first_invoice] + [invoice for invoice in candidates if invoice.pk != first_invoice.pk]
    plan, remaining = [], amount
    for invoice in candidates:
        if remaining <= 0:
            break
        due = invoice.total - invoice.settled_amount
        if due <= 0:
            continue
        portion = min(due, remaining)
        plan.append((invoice, portion))
        remaining -= portion
    return plan


@transaction.atomic
def record_payment(
    *,
    customer: Customer,
    payment: PaymentInput,
    payment_date: date,
    user,
    collected_by=None,
    notes: str = "",
    allocations=None,
    oldest_first: bool = False,
    first_invoice=None,
    submission_key=None,
    request=None,
) -> CustomerPayment:
    """Record money received from a customer and, optionally, allocate it.

    Pass explicit ``allocations`` as ``(invoice, amount)`` pairs, or ``oldest_first=True`` to
    spread it automatically. What is not allocated stays as customer credit (FR-035).
    """
    if submission_key is not None:
        existing = CustomerPayment.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    customer = lock_customer(customer)
    amount = round_money(payment.amount)
    reference = payment.reference.strip()
    if amount <= 0:
        raise PaymentError("The payment amount must be more than zero.")
    if payment.method not in PaymentMethod.values:
        raise PaymentError("Choose how the customer paid.")
    if payment.method != PaymentMethod.CASH and not reference:
        raise PaymentError("Enter the cheque number or transaction ID for a non-cash payment.")
    if payment_date > timezone.localdate():
        raise PaymentError("The payment date cannot be in the future.")
    receipt = CustomerPayment.objects.create(
        payment_number=next_document_number(PAYMENT_PREFIX),
        customer=customer,
        payment_date=payment_date,
        amount=amount,
        method=payment.method,
        reference=reference,
        collected_by=collected_by,
        notes=notes,
        received_by=user,
        submission_key=submission_key,
    )
    try:
        post_customer_payment(receipt, user=user)
    except AccountingError as exc:
        raise PaymentError(str(exc)) from exc
    if allocations is None and oldest_first:
        allocations = oldest_first_plan(customer, amount, first_invoice)
    allocations = [(invoice, value) for invoice, value in (allocations or []) if value]
    if allocations:
        allocate(receipt, allocations, user=user, record=False)
        receipt.refresh_from_db()
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=receipt,
        details={"amount": str(amount), "method": payment.method, "allocated": str(receipt.allocated_amount)},
    )
    return receipt


@transaction.atomic
def pay_supplier(
    *,
    supplier,
    amount: Decimal,
    payment_date: date,
    paid_from,
    user,
    reference: str = "",
    notes: str = "",
    submission_key=None,
    request=None,
) -> SupplierPayment:
    """Record a payment to a supplier and post it against accounts payable.

    Re-submitting the same ``submission_key`` returns the payment already recorded.
    """
    if submission_key is not None:
        existing = SupplierPayment.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    amount = round_money(amount)
    if amount <= 0:
        raise PaymentError("The payment amount must be more than zero.")
    if payment_date > timezone.localdate():
        raise PaymentError("The payment date cannot be in the future.")
    if not supplier.active:
        raise PaymentError(f"{supplier} is inactive.")
    if not (paid_from.is_cash and paid_from.active):
        raise PaymentError("Choose an active cash or bank account to pay from.")
    payment = SupplierPayment.objects.create(
        payment_number=next_document_number(SUPPLIER_PAYMENT_PREFIX),
        supplier=supplier,
        payment_date=payment_date,
        amount=amount,
        paid_from=paid_from,
        reference=reference.strip(),
        notes=notes,
        paid_by=user,
        submission_key=submission_key,
    )
    try:
        post_supplier_payment(payment, user=user)
    except AccountingError as exc:
        raise PaymentError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=payment,
        details={"amount": str(amount), "paid_from": paid_from.code},
    )
    return payment
