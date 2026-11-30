"""The only code that changes customer container holdings (SRS FR-043 to FR-046, AT-07)."""

from dataclasses import dataclass
from datetime import date

from django.db import transaction

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.catalog.models import ContainerType
from apps.core.models import next_document_number
from apps.customers.models import Customer

from .models import (
    ADJUSTMENT_TYPES,
    INCREASING_TYPES,
    ContainerTransaction,
    ContainerTransactionType,
    CustomerContainerBalance,
)

TRANSACTION_PREFIX = "CT"


class ContainerError(Exception):
    """A container posting that breaks a business rule; nothing is saved."""


@dataclass(frozen=True)
class ContainerEntry:
    container_type: ContainerType
    transaction_type: str
    quantity: int


def customer_holding(customer: Customer, container_type: ContainerType) -> int:
    row = CustomerContainerBalance.objects.filter(customer=customer, container_type=container_type).first()
    return row.quantity if row else 0


@transaction.atomic
def post_container_transactions(
    *,
    customer: Customer,
    entries: list[ContainerEntry],
    transaction_date: date,
    user,
    invoice=None,
    sales_return=None,
    delivery=None,
    handled_by=None,
    reason: str = "",
    notes: str = "",
    submission_key=None,
) -> list[ContainerTransaction]:
    """Post container movements for one customer in the order given.

    Give full containers before taking empties back, so a customer can swap in one visit. What a
    customer holds can never go negative: empties beyond the recorded holding need an opening
    balance or adjustment first.
    """
    if submission_key is not None:
        if len(entries) != 1:
            raise ContainerError("A form submission posts exactly one container transaction.")
        existing = ContainerTransaction.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return [existing]
    customer = Customer.objects.select_for_update().get(pk=customer.pk)
    posted = []
    for entry in entries:
        if entry.transaction_type not in ContainerTransactionType.values:
            raise ContainerError("Unknown container transaction type.")
        if int(entry.quantity) != entry.quantity or entry.quantity <= 0:
            raise ContainerError(
                f"{entry.container_type.name}: enter a whole number of containers above zero."
            )
        if entry.transaction_type in ADJUSTMENT_TYPES and not reason:
            raise ContainerError("Choose a reason for the adjustment.")
        quantity = int(entry.quantity)
        balance, _ = CustomerContainerBalance.objects.select_for_update().get_or_create(
            customer=customer, container_type=entry.container_type
        )
        change = quantity if entry.transaction_type in INCREASING_TYPES else -quantity
        if balance.quantity + change < 0:
            raise ContainerError(
                f"{customer.name} holds {balance.quantity} x {entry.container_type.name}, so {quantity} "
                "cannot be taken back. Record the customer's opening balance or an adjustment first."
            )
        balance.quantity += change
        balance.save(update_fields=["quantity", "updated_at"])
        posted.append(
            ContainerTransaction.objects.create(
                transaction_number=next_document_number(TRANSACTION_PREFIX),
                customer=customer,
                container_type=entry.container_type,
                transaction_type=entry.transaction_type,
                quantity=quantity,
                balance_after=balance.quantity,
                transaction_date=transaction_date,
                invoice=invoice,
                sales_return=sales_return,
                delivery=delivery,
                handled_by=handled_by,
                reason=reason if entry.transaction_type in ADJUSTMENT_TYPES else "",
                notes=notes,
                posted_by=user,
                submission_key=submission_key,
            )
        )
    return posted


@transaction.atomic
def adjust_holding(
    *,
    customer: Customer,
    container_type: ContainerType,
    transaction_type: str,
    quantity: int,
    reason: str,
    transaction_date: date,
    user,
    submission_key,
    notes: str = "",
    request=None,
) -> ContainerTransaction:
    """An authorised correction, for example a customer's opening balance (FR-044)."""
    if transaction_type not in ADJUSTMENT_TYPES:
        raise ContainerError("Choose whether the customer holds more or fewer containers.")
    already = ContainerTransaction.objects.filter(submission_key=submission_key).exists()
    (transaction_record,) = post_container_transactions(
        customer=customer,
        entries=[ContainerEntry(container_type, transaction_type, quantity)],
        transaction_date=transaction_date,
        user=user,
        reason=reason,
        notes=notes,
        submission_key=submission_key,
    )
    if not already:
        record_event(
            AuditEvent.Action.RECORD_POSTED,
            actor=user,
            request=request,
            obj=transaction_record,
            details={
                "customer": customer.customer_code,
                "change": transaction_record.change,
                "reason": reason,
            },
        )
    return transaction_record
