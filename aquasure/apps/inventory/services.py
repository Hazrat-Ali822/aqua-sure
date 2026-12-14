"""The only code that changes stock (SRS FR-024 to FR-028, BR-003, BR-004).

Every change is a posted ``StockMovement`` with lines; balances are updated in the same
transaction while their rows are locked, so concurrent postings cannot oversell (AT-12).
Costing is perpetual weighted average (proposed in SRS section 11, pending accountant approval):
receipts and production output come in at their cost, issues go out at the current average.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from apps.accounting.posting import post_stock_adjustment, post_stock_reversal
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.catalog.models import ProductVariant
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, is_whole, round_cost, round_money, round_quantity
from apps.materials.models import RawMaterial

from .models import MovementType, StockBalance, StockMovement, StockMovementLine, Warehouse

MOVEMENT_PREFIX = "SM"
REVERSIBLE_TYPES = frozenset({MovementType.ADJUSTMENT})


class StockError(Exception):
    """A stock posting that breaks a business rule; nothing is saved."""


class InsufficientStock(StockError):
    def __init__(self, item, warehouse, available: Decimal, requested: Decimal):
        self.item, self.warehouse, self.available, self.requested = item, warehouse, available, requested
        super().__init__(
            f"Not enough {item} in {warehouse}: {_plain(available)} available, {_plain(requested)} needed."
        )


def _plain(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


@dataclass(frozen=True)
class StockLine:
    """One requested change.

    Stock coming in needs ``unit_cost`` or an exact ``total_cost`` (used when the value is known
    to the paisa, for example a batch's material cost). Stock going out is always valued at the
    current average cost, and these fields are ignored.
    """

    item: ProductVariant | RawMaterial
    qty_in: Decimal = ZERO
    qty_out: Decimal = ZERO
    unit_cost: Decimal | None = None
    total_cost: Decimal | None = None

    def validate(self) -> None:
        if not isinstance(self.item, ProductVariant | RawMaterial):
            raise StockError("A stock line must be a product variant or a raw material.")
        if (self.qty_in > 0) == (self.qty_out > 0) or self.qty_in < 0 or self.qty_out < 0:
            raise StockError(f"{self.item}: a line must move a positive quantity in exactly one direction.")
        if isinstance(self.item, ProductVariant) and not is_whole(self.qty_in + self.qty_out):
            raise StockError(
                f"{self.item}: bottles and packs are counted in whole units; enter a whole number."
            )
        if self.qty_in > 0:
            cost = self.total_cost if self.total_cost is not None else self.unit_cost
            if cost is None or cost < 0:
                raise StockError(f"{self.item}: stock coming in needs a cost of zero or more.")


def item_fields(item) -> dict:
    """The foreign-key fields that identify ``item`` on balances and movement lines."""
    if isinstance(item, ProductVariant):
        return {"product_variant": item, "raw_material": None}
    return {"product_variant": None, "raw_material": item}


def _item_key(item) -> tuple[str, int]:
    return ("variant" if isinstance(item, ProductVariant) else "material", item.pk)


def _lock_balance(warehouse: Warehouse, item) -> StockBalance:
    fields = item_fields(item)
    balance, _ = StockBalance.objects.select_for_update().get_or_create(warehouse=warehouse, **fields)
    return balance


def available_quantity(warehouse: Warehouse, item) -> Decimal:
    balance = StockBalance.objects.filter(warehouse=warehouse, **item_fields(item)).first()
    return balance.quantity_on_hand if balance else ZERO


@transaction.atomic
def post_movement(
    *,
    movement_type: str,
    warehouse: Warehouse,
    lines: list[StockLine],
    user,
    movement_date: date | None = None,
    source: models.Model | None = None,
    source_number: str = "",
    reason: str = "",
    notes: str = "",
    reverses: StockMovement | None = None,
    submission_key=None,
) -> StockMovement:
    """Post one stock movement atomically, or raise ``StockError`` and post nothing.

    A repeated ``submission_key`` returns the movement already posted with it.
    """
    if submission_key is not None:
        existing = StockMovement.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    if not lines:
        raise StockError("A stock movement needs at least one line.")
    for line in lines:
        line.validate()
    if not warehouse.active:
        raise StockError(f"{warehouse} is inactive and cannot receive or issue stock.")

    # Lock every affected balance in a fixed order so concurrent postings cannot deadlock.
    balances = {}
    for line in sorted(lines, key=lambda line: _item_key(line.item)):
        key = _item_key(line.item)
        if key not in balances:
            balances[key] = _lock_balance(warehouse, line.item)

    movement = StockMovement.objects.create(
        movement_number=next_document_number(MOVEMENT_PREFIX),
        movement_type=movement_type,
        warehouse=warehouse,
        movement_date=movement_date or timezone.localdate(),
        source_type=source._meta.label_lower if source is not None else "",
        source_id=str(source.pk) if source is not None else "",
        source_number=source_number,
        reason=reason,
        notes=notes,
        reverses=reverses,
        posted_by=user,
        submission_key=submission_key,
    )
    for line in lines:
        balance = balances[_item_key(line.item)]
        if line.qty_out > 0:
            quantity = round_quantity(line.qty_out)
            if balance.quantity_on_hand < quantity:
                raise InsufficientStock(line.item, warehouse, balance.quantity_on_hand, quantity)
            unit_cost = balance.average_cost
            # Issuing the last units takes the remaining value exactly, so no paisa is left behind.
            if quantity == balance.quantity_on_hand:
                total_cost = balance.total_value
            else:
                total_cost = min(round_money(quantity * unit_cost), balance.total_value)
            balance.quantity_on_hand -= quantity
            balance.total_value -= total_cost
        else:
            quantity = round_quantity(line.qty_in)
            if line.total_cost is not None:
                total_cost = round_money(line.total_cost)
                unit_cost = round_cost(total_cost / quantity)
            else:
                unit_cost = round_cost(line.unit_cost)
                total_cost = round_money(quantity * unit_cost)
            balance.quantity_on_hand += quantity
            balance.total_value += total_cost
        balance.average_cost = (
            round_cost(balance.total_value / balance.quantity_on_hand)
            if balance.quantity_on_hand
            else unit_cost
        )
        StockMovementLine.objects.create(
            movement=movement,
            qty_in=quantity if line.qty_in > 0 else ZERO,
            qty_out=quantity if line.qty_out > 0 else ZERO,
            unit_cost=unit_cost,
            total_cost=total_cost,
            quantity_after=balance.quantity_on_hand,
            average_cost_after=balance.average_cost,
            **item_fields(line.item),
        )
    for balance in balances.values():
        balance.save(update_fields=["quantity_on_hand", "total_value", "average_cost", "updated_at"])
    return movement


@dataclass(frozen=True)
class TransferLine:
    item: ProductVariant | RawMaterial
    quantity: Decimal


@transaction.atomic
def transfer_stock(
    *,
    from_warehouse: Warehouse,
    to_warehouse: Warehouse,
    lines: list[TransferLine],
    user,
    movement_date: date | None = None,
    source: models.Model | None = None,
    source_number: str = "",
    notes: str = "",
) -> tuple[StockMovement, StockMovement]:
    """Move stock between two locations as a pair of movements: out of one, into the other.

    Stock arrives at exactly the value it left with, so a transfer never changes total stock
    value (ERD section 8). Returns ``(movement_out, movement_in)``.
    """
    if from_warehouse.pk == to_warehouse.pk:
        raise StockError("A transfer needs two different locations.")
    if not lines:
        raise StockError("A transfer needs at least one line.")
    for line in lines:
        if line.quantity <= 0:
            raise StockError(f"{line.item}: the transfer quantity must be positive.")
    # Lock both sides in one global order so transfers in opposite directions cannot deadlock.
    keys = sorted(
        {
            (warehouse.pk, _item_key(line.item))
            for warehouse in (from_warehouse, to_warehouse)
            for line in lines
        }
    )
    items = {_item_key(line.item): line.item for line in lines}
    warehouses = {from_warehouse.pk: from_warehouse, to_warehouse.pk: to_warehouse}
    for warehouse_pk, item_key in keys:
        _lock_balance(warehouses[warehouse_pk], items[item_key])

    common = {
        "user": user,
        "movement_date": movement_date,
        "source": source,
        "source_number": source_number,
        "notes": notes,
    }
    movement_out = post_movement(
        movement_type=MovementType.TRANSFER_OUT,
        warehouse=from_warehouse,
        lines=[StockLine(item=line.item, qty_out=line.quantity) for line in lines],
        **common,
    )
    movement_in = post_movement(
        movement_type=MovementType.TRANSFER_IN,
        warehouse=to_warehouse,
        lines=[
            StockLine(item=line.item, qty_in=line.qty_out, total_cost=line.total_cost)
            for line in movement_out.lines.select_related("product_variant", "raw_material").order_by("id")
        ],
        **common,
    )
    return movement_out, movement_in


@transaction.atomic
def post_adjustment(
    *,
    warehouse: Warehouse,
    lines: list[StockLine],
    user,
    movement_date: date,
    reason: str,
    notes: str = "",
    submission_key=None,
    request=None,
) -> StockMovement:
    """Post a stock adjustment and its journal (opening stock, count corrections, damage, loss)."""
    if submission_key is not None:
        existing = StockMovement.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    movement = post_movement(
        movement_type=MovementType.ADJUSTMENT,
        warehouse=warehouse,
        lines=lines,
        user=user,
        movement_date=movement_date,
        reason=reason,
        notes=notes,
        submission_key=submission_key,
    )
    try:
        post_stock_adjustment(movement, user=user)
    except AccountingError as exc:
        raise StockError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=movement,
        details={"reason": reason, "lines": len(lines)},
    )
    return movement


@transaction.atomic
def reverse_movement(movement: StockMovement, *, user, notes: str, request=None) -> StockMovement:
    """Post the exact opposite of ``movement`` (AT-10). Only stock adjustments are reversible here;
    documents such as receipts and batches need their own reversal rules."""
    movement = StockMovement.objects.select_for_update().get(pk=movement.pk)
    if movement.movement_type not in REVERSIBLE_TYPES:
        raise StockError(f"{movement.get_movement_type_display()} movements cannot be reversed here.")
    if StockMovement.objects.filter(reverses=movement).exists():
        raise StockError(f"{movement.movement_number} has already been reversed.")
    if not notes.strip():
        raise StockError("Give a reason for the reversal.")
    lines = [
        StockLine(item=line.item, qty_out=line.qty_in)
        if line.qty_in > 0
        else StockLine(item=line.item, qty_in=line.qty_out, total_cost=line.total_cost)
        for line in movement.lines.select_related("product_variant", "raw_material")
    ]
    reversal = post_movement(
        movement_type=MovementType.REVERSAL,
        warehouse=movement.warehouse,
        lines=lines,
        user=user,
        source=movement,
        source_number=movement.movement_number,
        notes=notes,
        reverses=movement,
    )
    try:
        post_stock_reversal(reversal, movement, user=user)
    except AccountingError as exc:
        raise StockError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_REVERSED,
        actor=user,
        request=request,
        obj=movement,
        details={"reversal": reversal.movement_number, "reason": notes},
    )
    return reversal
