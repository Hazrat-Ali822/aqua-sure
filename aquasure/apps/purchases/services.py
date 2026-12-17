"""Purchase workflow: approve, cancel and receive (SRS workflow 6.1, AT-01)."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounting.posting import post_goods_receipt
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_quantity
from apps.inventory.models import MovementType, Warehouse
from apps.inventory.services import StockError, StockLine, post_movement

from .models import (
    RECEIVABLE_STATUSES,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseStatus,
)

PURCHASE_PREFIX = "PO"
RECEIPT_PREFIX = "GRN"


class PurchaseError(Exception):
    """A purchase action that breaks a business rule; nothing is saved."""


def assign_purchase_number(purchase: PurchaseOrder) -> None:
    """Give a new purchase order its number. Call inside the transaction that saves it."""
    if not purchase.purchase_number:
        purchase.purchase_number = next_document_number(PURCHASE_PREFIX)


def _locked(purchase: PurchaseOrder) -> PurchaseOrder:
    return PurchaseOrder.objects.select_for_update().get(pk=purchase.pk)


@transaction.atomic
def approve_purchase(purchase: PurchaseOrder, *, user, request=None) -> PurchaseOrder:
    purchase = _locked(purchase)
    if purchase.status != PurchaseStatus.DRAFT:
        raise PurchaseError(
            f"Only draft purchase orders can be approved; this one is {purchase.get_status_display()}."
        )
    if not purchase.items.exists():
        raise PurchaseError("Add at least one item before approving.")
    purchase.status = PurchaseStatus.APPROVED
    purchase.approved_by = user
    purchase.approved_at = timezone.now()
    purchase.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=purchase,
        details={"total": str(purchase.total)},
    )
    return purchase


@transaction.atomic
def cancel_purchase(purchase: PurchaseOrder, *, user, reason: str, request=None) -> PurchaseOrder:
    purchase = _locked(purchase)
    if purchase.status not in (PurchaseStatus.DRAFT, PurchaseStatus.APPROVED):
        raise PurchaseError(
            "A purchase order that has received goods, or is already closed, cannot be cancelled."
        )
    if purchase.receipts.exists():
        raise PurchaseError("This purchase order has receipts and cannot be cancelled.")
    if not reason.strip():
        raise PurchaseError("Give a reason for cancelling.")
    purchase.status = PurchaseStatus.CANCELLED
    purchase.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED,
        actor=user,
        request=request,
        obj=purchase,
        details={"reason": reason},
    )
    return purchase


@transaction.atomic
def close_purchase(purchase: PurchaseOrder, *, user, reason: str, request=None) -> PurchaseOrder:
    """Stop waiting for the rest of a part-received order.

    Nothing is posted: only the good quantity that arrived ever entered stock or the supplier's account.
    """
    purchase = _locked(purchase)
    if purchase.status != PurchaseStatus.PARTIALLY_RECEIVED:
        raise PurchaseError("Only an order that has partly arrived can be closed.")
    reason = reason.strip()[:500]
    if not reason:
        raise PurchaseError("Give a reason for closing.")
    purchase.status = PurchaseStatus.CLOSED
    purchase.closed_by = user
    purchase.closed_at = timezone.now()
    purchase.close_reason = reason
    purchase.save(update_fields=["status", "closed_by", "closed_at", "close_reason", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_UPDATED,
        actor=user,
        request=request,
        obj=purchase,
        details={"closed_without_the_rest": reason},
    )
    return purchase


@dataclass(frozen=True)
class ReceiptLine:
    purchase_item: PurchaseOrderItem
    accepted_qty: Decimal
    rejected_qty: Decimal


@transaction.atomic
def receive_goods(
    purchase: PurchaseOrder,
    *,
    lines: list[ReceiptLine],
    warehouse: Warehouse,
    received_date: date,
    user,
    submission_key: uuid.UUID,
    notes: str = "",
    request=None,
) -> PurchaseReceipt:
    """Post a goods receipt. Accepted quantities enter stock at the net purchase cost.

    Re-submitting the same ``submission_key`` returns the receipt already posted instead of
    posting it twice.
    """
    existing = PurchaseReceipt.objects.filter(submission_key=submission_key).first()
    if existing is not None:
        return existing

    purchase = _locked(purchase)
    if purchase.status not in RECEIVABLE_STATUSES:
        raise PurchaseError(
            f"Goods can be received only on approved orders; this one is {purchase.get_status_display()}."
        )
    items = {item.pk: item for item in purchase.items.select_for_update().select_related("raw_material")}

    effective = []
    for line in lines:
        item = items.get(line.purchase_item.pk)
        if item is None:
            raise PurchaseError("A receipt line does not belong to this purchase order.")
        accepted, rejected = round_quantity(line.accepted_qty), round_quantity(line.rejected_qty)
        if accepted < 0 or rejected < 0:
            raise PurchaseError(f"{item.raw_material}: quantities cannot be negative.")
        if accepted + rejected == 0:
            continue
        if accepted > item.outstanding_qty:
            raise PurchaseError(
                f"{item.raw_material}: {accepted} accepted is more than the "
                f"{item.outstanding_qty} still on order."
            )
        effective.append((item, accepted, rejected))
    if not effective:
        raise PurchaseError("Enter the quantity received for at least one item.")

    receipt = PurchaseReceipt.objects.create(
        receipt_number=next_document_number(RECEIPT_PREFIX),
        purchase=purchase,
        warehouse=warehouse,
        received_date=received_date,
        notes=notes,
        received_by=user,
        submission_key=submission_key,
    )
    stock_lines = []
    for item, accepted, rejected in effective:
        PurchaseReceiptItem.objects.create(
            receipt=receipt,
            purchase_item=item,
            received_qty=accepted + rejected,
            accepted_qty=accepted,
            rejected_qty=rejected,
            unit_cost=item.net_unit_cost,
        )
        if accepted > 0:
            stock_lines.append(
                StockLine(item=item.raw_material, qty_in=accepted, unit_cost=item.net_unit_cost)
            )
        item.accepted_qty += accepted
        item.rejected_qty += rejected
        item.save(update_fields=["accepted_qty", "rejected_qty"])

    if stock_lines:
        try:
            movement = post_movement(
                movement_type=MovementType.PURCHASE_RECEIPT,
                warehouse=warehouse,
                lines=stock_lines,
                user=user,
                movement_date=received_date,
                source=receipt,
                source_number=receipt.receipt_number,
            )
            post_goods_receipt(receipt, movement, user=user)
        except (StockError, AccountingError) as exc:
            raise PurchaseError(str(exc)) from exc

    fully_received = all(item.accepted_qty >= item.ordered_qty for item in items.values())
    purchase.status = PurchaseStatus.RECEIVED if fully_received else PurchaseStatus.PARTIALLY_RECEIVED
    purchase.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=receipt,
        details={"purchase": purchase.purchase_number, "lines": len(effective)},
    )
    return receipt


def outstanding_items(purchase: PurchaseOrder) -> list[PurchaseOrderItem]:
    return [
        item for item in purchase.items.select_related("raw_material__unit") if item.outstanding_qty > ZERO
    ]
