"""Load to settlement (SRS workflow 6.6, FR-065 to FR-080, BR-011 to BR-015, AT-13 to AT-19)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounting.posting import post_cash_settlement, post_load_shortage, post_shortage_waiver
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.catalog.models import ContainerType, ProductVariant
from apps.containers.models import ContainerTransaction, ContainerTransactionType
from apps.containers.services import ContainerEntry, ContainerError, post_container_transactions
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money, round_quantity
from apps.customers.models import Customer
from apps.employees.models import WORKING_STATUSES
from apps.expenses.services import approved_route_expenses, has_draft_route_expenses
from apps.inventory.models import MovementType, WarehouseType
from apps.inventory.services import StockError, StockLine, TransferLine, post_movement, transfer_stock
from apps.payments.models import CustomerPayment, PaymentMethod
from apps.payments.services import PaymentError, PaymentInput, lock_customer, record_payment
from apps.sales.models import SalesChannel, SalesOrder, SalesOrderItem
from apps.sales.services import InvoiceLine, SalesError, post_invoice, require_whole_units

from .models import (
    LOADING_STATUSES,
    OPEN_LOAD_STATUSES,
    Delivery,
    DeliveryItem,
    DropStatus,
    EmployeeShortage,
    LoadStatus,
    SalesmanLoad,
    SalesmanLoadContainer,
    SalesmanLoadItem,
    SalesmanSettlement,
    SettlementStatus,
    ShortageStatus,
    ShortageType,
)

LOAD_PREFIX = "LD"
DROP_PREFIX = "DL"
SETTLEMENT_PREFIX = "STL"
SHORTAGE_PREFIX = "SH"


class RouteError(Exception):
    """A route action that breaks a business rule; nothing is saved."""


def assign_load_number(load: SalesmanLoad) -> None:
    """Give a new load its number. Call inside the transaction that saves it."""
    if not load.load_number:
        load.load_number = next_document_number(LOAD_PREFIX)


def _locked(load: SalesmanLoad) -> SalesmanLoad:
    return (
        SalesmanLoad.objects.select_for_update(of=("self",))
        .select_related("salesman", "driver", "vehicle_location", "source_warehouse")
        .get(pk=load.pk)
    )


def _check_open_load_rule(load: SalesmanLoad) -> None:
    """FR-068 / AT-19: one open load per salesman and per vehicle stock location."""
    others = SalesmanLoad.objects.filter(status__in=OPEN_LOAD_STATUSES).exclude(pk=load.pk)
    clash = others.filter(salesman=load.salesman).first()
    if clash is not None:
        raise RouteError(
            f"{load.salesman.full_name} already has an open load ({clash.load_number}). Settle it first."
        )
    clash = others.filter(vehicle_location=load.vehicle_location).first()
    if clash is not None:
        raise RouteError(
            f"{load.vehicle_location} already has an open load ({clash.load_number}). Settle it first."
        )


def _check_header(load: SalesmanLoad) -> None:
    if load.vehicle_location.warehouse_type != WarehouseType.VEHICLE or not load.vehicle_location.active:
        raise RouteError("The load needs an active vehicle stock location.")
    if load.source_warehouse.warehouse_type != WarehouseType.MAIN or not load.source_warehouse.active:
        raise RouteError("Stock is issued from an active main warehouse.")
    for person in (load.salesman, load.driver):
        if person is not None and person.employment_status not in WORKING_STATUSES:
            raise RouteError(f"{person.full_name} is not a working employee.")


# ---- Issue, top-up, acceptance, cancellation ------------------------------------------------------


@dataclass(frozen=True)
class IssueLine:
    product_variant: ProductVariant
    quantity: Decimal


@transaction.atomic
def issue_stock(load: SalesmanLoad, *, lines: list[IssueLine], user, request=None) -> SalesmanLoad:
    """Transfer stock from the source warehouse to the vehicle (FR-067, AT-13).

    The first issue opens the load; later issues are top-ups on the same load.
    """
    load = _locked(load)
    if load.status not in LOADING_STATUSES:
        raise RouteError(f"Stock can no longer be issued to {load.load_number}.")
    lines = [line for line in lines if line.quantity]
    if not lines:
        raise RouteError("Enter a quantity for at least one product.")
    variants = [line.product_variant.pk for line in lines]
    if len(set(variants)) != len(variants):
        raise RouteError("Each product can appear only once.")
    for line in lines:
        if line.quantity < 0:
            raise RouteError(f"{line.product_variant}: quantities cannot be negative.")
        if not line.product_variant.active:
            raise RouteError(f"{line.product_variant} is inactive.")
        try:
            require_whole_units(line.product_variant, line.quantity)
        except SalesError as exc:
            raise RouteError(str(exc)) from exc

    first_issue = load.status == LoadStatus.DRAFT
    if first_issue:
        _check_header(load)
        _check_open_load_rule(load)
        load.status = LoadStatus.ISSUED
        load.issued_by = user
        load.issued_at = timezone.now()
        try:
            with transaction.atomic():
                load.save(update_fields=["status", "issued_by", "issued_at", "updated_at"])
        except IntegrityError as exc:
            raise RouteError("This salesman or vehicle already has an open load.") from exc
    try:
        transfer_stock(
            from_warehouse=load.source_warehouse,
            to_warehouse=load.vehicle_location,
            lines=[TransferLine(line.product_variant, round_quantity(line.quantity)) for line in lines],
            user=user,
            source=load,
            source_number=load.load_number,
            notes="Load issue" if first_issue else "Load top-up",
        )
    except StockError as exc:
        raise RouteError(str(exc)) from exc
    for line in lines:
        item, _ = SalesmanLoadItem.objects.select_for_update().get_or_create(
            load=load, product_variant=line.product_variant
        )
        item.loaded_qty += round_quantity(line.quantity)
        item.save(update_fields=["loaded_qty"])
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=load,
        details={
            "event": "issue" if first_issue else "top-up",
            "lines": {line.product_variant.sku: str(line.quantity) for line in lines},
        },
    )
    return load


@transaction.atomic
def accept_load(load: SalesmanLoad, *, user, request=None, at: datetime | None = None) -> SalesmanLoad:
    """The salesman confirms the stock received and leaves on the route (FR-066)."""
    load = _locked(load)
    if load.status != LoadStatus.ISSUED:
        raise RouteError("Only an issued load waiting for the salesman can be accepted.")
    if load.salesman.user_id != user.pk:
        raise RouteError("Only the load's salesman can accept it.")
    load.status = LoadStatus.ON_ROUTE
    load.accepted_at = at or timezone.now()
    load.save(update_fields=["status", "accepted_at", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=load,
        details={"event": "accepted"},
    )
    return load


@transaction.atomic
def cancel_load(load: SalesmanLoad, *, user, reason: str, request=None) -> SalesmanLoad:
    load = _locked(load)
    if load.status != LoadStatus.DRAFT:
        raise RouteError("Only a draft load can be cancelled. Issued stock comes back through check-in.")
    if not reason.strip():
        raise RouteError("Give a reason for cancelling.")
    for drop in load.drops.select_for_update().filter(status=DropStatus.PLANNED):
        drop.status = DropStatus.CANCELLED
        drop.save(update_fields=["status", "updated_at"])
    load.status = LoadStatus.CANCELLED
    load.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED, actor=user, request=request, obj=load, details={"reason": reason}
    )
    return load


# ---- Drops ----------------------------------------------------------------------------------------


@transaction.atomic
def plan_order_drop(load: SalesmanLoad, order: SalesOrder, *, user, request=None) -> Delivery:
    """Put a pre-booked order on a load as a planned drop (FR-070)."""
    load = _locked(load)
    if load.status not in LOADING_STATUSES:
        raise RouteError(f"Orders can no longer be added to {load.load_number}.")
    order = SalesOrder.objects.select_for_update(of=("self",)).select_related("customer").get(pk=order.pk)
    if not order.is_open:
        raise RouteError(f"Order {order.order_number} is {order.get_status_display().lower()}.")
    if not order.customer.active:
        raise RouteError(f"{order.customer} is inactive.")
    planned = Delivery.objects.filter(order=order, status=DropStatus.PLANNED).select_related("load").first()
    if planned is not None:
        raise RouteError(f"Order {order.order_number} is already planned on {planned.load.load_number}.")
    drop = Delivery.objects.create(
        delivery_number=next_document_number(DROP_PREFIX),
        load=load,
        customer=order.customer,
        order=order,
        status=DropStatus.PLANNED,
    )
    record_event(
        AuditEvent.Action.RECORD_CREATED,
        actor=user,
        request=request,
        obj=drop,
        details={"order": order.order_number},
    )
    return drop


@transaction.atomic
def cancel_planned_drop(drop: Delivery, *, user, reason: str, request=None) -> Delivery:
    drop = Delivery.objects.select_for_update().get(pk=drop.pk)
    if drop.status != DropStatus.PLANNED:
        raise RouteError("Only a planned delivery can be cancelled.")
    if not reason.strip():
        raise RouteError("Give a reason for cancelling.")
    drop.status = DropStatus.CANCELLED
    drop.notes = reason.strip()
    drop.save(update_fields=["status", "notes", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED, actor=user, request=request, obj=drop, details={"reason": reason}
    )
    return drop


@dataclass(frozen=True)
class DropLine:
    product_variant: ProductVariant
    delivered: Decimal
    returned: Decimal = ZERO
    undelivered: Decimal = ZERO
    order_item: SalesOrderItem | None = None

    @property
    def dispatched(self) -> Decimal:
        return self.delivered + self.returned + self.undelivered


@transaction.atomic
def post_drop(
    load: SalesmanLoad,
    *,
    lines: list[DropLine],
    user,
    submission_key: uuid.UUID,
    customer: Customer | None = None,
    planned_drop: Delivery | None = None,
    empties: list[tuple[ContainerType, int]] = (),
    payment: PaymentInput | None = None,
    receiver_name: str = "",
    notes: str = "",
    delivered_at: datetime | None = None,
    request=None,
) -> Delivery:
    """Record one customer visit on the route (FR-069 to FR-074, AT-14, AT-18).

    Delivered goods are invoiced and leave the vehicle stock; goods refused at the door or not
    delivered stay on the vehicle. Full containers given and empties collected update the
    customer's container holding. A payment collected is recorded against the salesman and applied
    to this drop's invoice first, then to the customer's oldest open invoices.
    """
    existing = Delivery.objects.filter(submission_key=submission_key).first()
    if existing is not None:
        return existing
    load = _locked(load)
    if not load.takes_deliveries_from(user):
        raise RouteError(
            "Deliveries can be saved once the salesman has started the route: "
            "their first delivery, or Accept load."
        )
    delivered_at = delivered_at or timezone.now()
    if load.status == LoadStatus.ISSUED:
        load = accept_load(load, user=user, request=request, at=delivered_at)
    if not load.visible_to(user):
        raise RouteError("You can record deliveries only on your own loads.")

    order = None
    if planned_drop is not None:
        drop = Delivery.objects.select_for_update().get(pk=planned_drop.pk)
        if drop.load_id != load.pk or drop.status != DropStatus.PLANNED:
            raise RouteError("This delivery is not planned on this load.")
        customer, order = drop.customer, drop.order
    else:
        if customer is None:
            raise RouteError("Choose the customer.")
        drop = Delivery(load=load, customer=customer)
    customer = lock_customer(customer)
    if not customer.active:
        raise RouteError(f"{customer} is inactive.")

    load_items = {item.product_variant_id: item for item in load.items.select_for_update()}
    order_item_ids = set(order.items.values_list("pk", flat=True)) if order is not None else set()
    clean_lines, seen = [], set()
    for line in lines:
        quantities = [round_quantity(q) for q in (line.delivered, line.returned, line.undelivered)]
        if any(q < 0 for q in quantities):
            raise RouteError(f"{line.product_variant}: quantities cannot be negative.")
        if sum(quantities) == 0:
            continue
        variant = line.product_variant
        if variant.pk in seen:
            raise RouteError(f"{variant} appears twice; combine the quantities.")
        seen.add(variant.pk)
        if variant.pk not in load_items:
            raise RouteError(f"{variant} is not on this load.")
        if line.order_item is not None and line.order_item.pk not in order_item_ids:
            raise RouteError(f"{variant}: the line does not belong to this drop's order.")
        try:
            require_whole_units(variant, *quantities)
        except SalesError as exc:
            raise RouteError(str(exc)) from exc
        clean_lines.append(DropLine(variant, *quantities, order_item=line.order_item))

    empties = [(container_type, int(quantity)) for container_type, quantity in empties if quantity]
    if any(quantity < 0 for _, quantity in empties):
        raise RouteError("Empties collected cannot be negative.")
    collected = round_money(payment.amount) if payment is not None and payment.amount else ZERO
    delivered_total = sum((line.delivered for line in clean_lines), ZERO)
    if not clean_lines and not empties and collected == 0:
        raise RouteError(
            "Record something for this delivery: goods taken to the customer, empties or a payment."
        )
    if delivered_total > 0 and not receiver_name.strip():
        raise RouteError("Enter who received the goods (proof of delivery).")

    when = delivered_at
    invoice = None
    try:
        if delivered_total > 0:
            invoice = post_invoice(
                customer=customer,
                warehouse=load.vehicle_location,
                lines=[
                    InvoiceLine(line.product_variant, line.delivered, line.order_item)
                    for line in clean_lines
                    if line.delivered > 0
                ],
                invoice_date=timezone.localdate(when),
                user=user,
                channel=SalesChannel.SALESMAN,
                salesman=load.salesman,
                order=order,
                prepaid=collected,
                handled_by=load.salesman,
            )
        receipt = None
        if collected > 0:
            receipt = record_payment(
                customer=customer,
                payment=PaymentInput(collected, payment.method, payment.reference),
                payment_date=timezone.localdate(when),
                user=user,
                collected_by=load.salesman,
                oldest_first=True,
                first_invoice=invoice,
            )
    except (SalesError, PaymentError) as exc:
        raise RouteError(str(exc)) from exc

    if not drop.delivery_number:
        drop.delivery_number = next_document_number(DROP_PREFIX)
    drop.status = DropStatus.DELIVERED if invoice is not None else DropStatus.NOT_DELIVERED
    drop.invoice = invoice
    drop.payment = receipt
    drop.received_by_name = receiver_name.strip()
    drop.delivered_at = when
    drop.notes = notes
    drop.posted_by = user
    drop.submission_key = submission_key
    drop.save()

    for line in clean_lines:
        DeliveryItem.objects.create(
            delivery=drop,
            product_variant=line.product_variant,
            order_item=line.order_item,
            dispatched_qty=line.dispatched,
            delivered_qty=line.delivered,
            returned_qty=line.returned,
            undelivered_qty=line.undelivered,
        )
        if line.delivered > 0:
            item = load_items[line.product_variant.pk]
            item.sold_qty += line.delivered
            item.save(update_fields=["sold_qty"])
    if empties:
        try:
            post_container_transactions(
                customer=customer,
                entries=[
                    ContainerEntry(container_type, ContainerTransactionType.RETURN, quantity)
                    for container_type, quantity in empties
                ],
                transaction_date=timezone.localdate(when),
                user=user,
                delivery=drop,
                handled_by=load.salesman,
            )
        except ContainerError as exc:
            raise RouteError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=drop,
        details={
            "load": load.load_number,
            "invoice": invoice.invoice_number if invoice else "",
            "collected": str(collected),
        },
    )
    return drop


# ---- Check-in and settlement ----------------------------------------------------------------------


@dataclass(frozen=True)
class ReturnCount:
    returned: Decimal = ZERO
    damaged: Decimal = ZERO
    short: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return self.returned + self.damaged + self.short


def container_summary(load: SalesmanLoad) -> dict[int, dict]:
    """Full containers given and empties collected on the load's drops, per container type."""
    summary: dict[int, dict] = {}
    issued = (
        ContainerTransaction.objects.filter(
            invoice__drop__load=load, transaction_type=ContainerTransactionType.ISSUE
        )
        .values("container_type")
        .annotate(quantity=Sum("quantity"))
    )
    collected = (
        ContainerTransaction.objects.filter(
            delivery__load=load, transaction_type=ContainerTransactionType.RETURN
        )
        .values("container_type")
        .annotate(quantity=Sum("quantity"))
    )
    for key, rows in (("issued", issued), ("collected", collected)):
        for row in rows:
            entry = summary.setdefault(row["container_type"], {"issued": 0, "collected": 0})
            entry[key] = row["quantity"]
    types = ContainerType.objects.in_bulk(summary.keys())
    for pk, entry in summary.items():
        entry["container_type"] = types[pk]
    return summary


def load_collections(load: SalesmanLoad) -> tuple[Decimal, Decimal]:
    """(cash, non-cash) collected on the load's drops. Only cash is handed over (FR-077)."""
    payments = CustomerPayment.objects.filter(drop__load=load)
    cash = payments.filter(method=PaymentMethod.CASH).aggregate(total=Sum("amount"))["total"] or ZERO
    non_cash = payments.filter(~Q(method=PaymentMethod.CASH)).aggregate(total=Sum("amount"))["total"] or ZERO
    return round_money(cash), round_money(non_cash)


@transaction.atomic
def check_in_load(
    load: SalesmanLoad,
    *,
    counts: dict[int, ReturnCount],
    container_counts: dict[int, ReturnCount],
    user,
    damaged_location=None,
    notes: str = "",
    request=None,
) -> SalesmanSettlement:
    """The storekeeper counts what came back (FR-075, FR-076, FR-078; AT-15, AT-16, AT-18).

    ``counts`` is keyed by load item id and ``container_counts`` by container type id. Every
    product must reconcile (loaded = sold + returned + damaged + short) and every container type
    (collected = returned + damaged + short), or nothing is posted. Good stock goes back to the
    source warehouse, damaged stock to a damaged-stock location, and shortages are charged to the
    salesman at the cost the stock left at.
    """
    load = _locked(load)
    if load.status not in (LoadStatus.ISSUED, LoadStatus.ON_ROUTE):
        raise RouteError("Only an issued load that is not yet checked in can be checked in.")
    if load.drops.filter(status=DropStatus.PLANNED).exists():
        raise RouteError("Save or cancel every planned delivery before checking in the load.")

    items = list(load.items.select_for_update().select_related("product_variant"))
    problems = []
    for item in items:
        count = counts.get(item.pk, ReturnCount())
        if min(count.returned, count.damaged, count.short) < 0:
            problems.append(f"{item.product_variant}: counts cannot be negative.")
            continue
        remaining = item.loaded_qty - item.sold_qty
        if count.total != remaining:
            problems.append(
                f"{item.product_variant}: loaded {_plain(item.loaded_qty)} less sold {_plain(item.sold_qty)} "
                f"leaves {_plain(remaining)}, but returned + damaged + short = {_plain(count.total)}."
            )
    summary = container_summary(load)
    for type_id, count in container_counts.items():
        if type_id not in summary and count.total:
            problems.append("Empties were counted for a container type that was not collected on this load.")
    for type_id, entry in summary.items():
        count = container_counts.get(type_id, ReturnCount())
        if min(count.returned, count.damaged, count.short) < 0:
            problems.append(f"{entry['container_type'].name}: counts cannot be negative.")
        elif count.total != entry["collected"]:
            problems.append(
                f"{entry['container_type'].name}: {entry['collected']} empties were collected, but "
                f"handed in + damaged + short = {_plain(count.total)}."
            )
    if problems:
        raise RouteError(" ".join(problems))

    damaged_lines = [item for item in items if counts.get(item.pk, ReturnCount()).damaged > 0]
    valid_damaged_location = (
        damaged_location is not None
        and damaged_location.warehouse_type == WarehouseType.DAMAGED
        and damaged_location.active
    )
    if damaged_lines and not valid_damaged_location:
        raise RouteError("Choose an active damaged-stock location for the damaged stock.")

    settlement = SalesmanSettlement.objects.create(
        settlement_number=next_document_number(SETTLEMENT_PREFIX),
        load=load,
        damaged_location=damaged_location if damaged_lines else None,
        stock_checked_by=user,
        stock_checked_at=timezone.now(),
        notes=notes,
    )

    def lines_for(field):
        return [
            (item, getattr(counts[item.pk], field))
            for item in items
            if item.pk in counts and getattr(counts[item.pk], field) > 0
        ]

    good, damaged, short = lines_for("returned"), lines_for("damaged"), lines_for("short")
    common = {"user": user, "source": load, "source_number": load.load_number}
    try:
        if good:
            transfer_stock(
                from_warehouse=load.vehicle_location,
                to_warehouse=load.source_warehouse,
                lines=[TransferLine(item.product_variant, quantity) for item, quantity in good],
                notes="Load return",
                **common,
            )
        if damaged:
            transfer_stock(
                from_warehouse=load.vehicle_location,
                to_warehouse=damaged_location,
                lines=[TransferLine(item.product_variant, quantity) for item, quantity in damaged],
                notes="Damaged on load",
                **common,
            )
        shortage_costs = {}
        if short:
            movement = post_movement(
                movement_type=MovementType.SHORTAGE,
                warehouse=load.vehicle_location,
                lines=[StockLine(item=item.product_variant, qty_out=quantity) for item, quantity in short],
                notes="Salesman shortage",
                **common,
            )
            shortage_costs = {line.product_variant_id: line.total_cost for line in movement.lines.all()}
            post_load_shortage(settlement, movement, entry_date=movement.movement_date, user=user)
    except (StockError, AccountingError) as exc:
        raise RouteError(str(exc)) from exc

    for item in items:
        count = counts.get(item.pk, ReturnCount())
        item.returned_qty, item.damaged_qty, item.short_qty = count.returned, count.damaged, count.short
        item.save(update_fields=["returned_qty", "damaged_qty", "short_qty"])
    for item, quantity in short:
        EmployeeShortage.objects.create(
            shortage_number=next_document_number(SHORTAGE_PREFIX),
            employee=load.salesman,
            load=load,
            settlement=settlement,
            shortage_type=ShortageType.STOCK,
            product_variant=item.product_variant,
            quantity=quantity,
            amount=shortage_costs[item.product_variant_id],
        )
    for type_id, entry in summary.items():
        count = container_counts.get(type_id, ReturnCount())
        SalesmanLoadContainer.objects.create(
            load=load,
            container_type=entry["container_type"],
            issued_qty=entry["issued"],
            collected_qty=entry["collected"],
            returned_qty=int(count.returned),
            damaged_qty=int(count.damaged),
            short_qty=int(count.short),
        )
        if count.short > 0:
            EmployeeShortage.objects.create(
                shortage_number=next_document_number(SHORTAGE_PREFIX),
                employee=load.salesman,
                load=load,
                settlement=settlement,
                shortage_type=ShortageType.CONTAINER,
                container_type=entry["container_type"],
                quantity=count.short,
            )
    load.status = LoadStatus.CHECKED_IN
    load.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=settlement,
        details={"load": load.load_number, "event": "stock checked in"},
    )
    return settlement


@transaction.atomic
def settle_cash(
    load: SalesmanLoad, *, cash_handed_over: Decimal, user, notes: str = "", request=None
) -> SalesmanSettlement:
    """The cashier receives the salesman's cash and the load is settled (FR-077, FR-080, AT-17).

    Expected cash is the cash collected on the load's drops less approved expenses paid from it;
    any shortfall is charged to the salesman. Settling locks the load.
    """
    load = _locked(load)
    if load.status != LoadStatus.CHECKED_IN:
        raise RouteError("Cash is settled after the storekeeper checks in the load.")
    settlement = SalesmanSettlement.objects.select_for_update().get(load=load)
    handed = round_money(cash_handed_over)
    if handed < 0:
        raise RouteError("The cash handed over cannot be negative.")
    if has_draft_route_expenses(load):
        raise RouteError("Approve or cancel the draft route expenses on this load before settling its cash.")
    cash, non_cash = load_collections(load)
    expenses = approved_route_expenses(load)
    expected = cash - expenses
    settlement.cash_collected = cash
    settlement.non_cash_collected = non_cash
    settlement.route_expenses = expenses
    settlement.cash_handed_over = handed
    settlement.cash_difference = handed - expected
    settlement.cash_received_by = user
    settlement.settled_at = timezone.now()
    settlement.status = SettlementStatus.SETTLED
    if notes.strip():
        settlement.notes = f"{settlement.notes}\n{notes.strip()}".strip()
    settlement.save()
    if settlement.cash_difference < 0:
        EmployeeShortage.objects.create(
            shortage_number=next_document_number(SHORTAGE_PREFIX),
            employee=load.salesman,
            load=load,
            settlement=settlement,
            shortage_type=ShortageType.CASH,
            amount=-settlement.cash_difference,
        )
    try:
        post_cash_settlement(settlement, expected_cash=expected, entry_date=timezone.localdate(), user=user)
    except AccountingError as exc:
        raise RouteError(str(exc)) from exc
    load.status = LoadStatus.SETTLED
    load.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=settlement,
        details={
            "expected_cash": str(expected),
            "route_expenses": str(expenses),
            "handed_over": str(handed),
            "difference": str(settlement.cash_difference),
        },
    )
    return settlement


@transaction.atomic
def waive_shortage(shortage: EmployeeShortage, *, user, reason: str, request=None) -> EmployeeShortage:
    """Waive what is still outstanding on a shortage, with the owner's approval and a reason (BR-015)."""
    shortage = EmployeeShortage.objects.select_for_update().get(pk=shortage.pk)
    if shortage.status != ShortageStatus.OPEN:
        raise RouteError("Only an open shortage can be waived.")
    if not reason.strip():
        raise RouteError("Give the reason for the waiver.")
    shortage.status = ShortageStatus.WAIVED
    shortage.waived_by = user
    shortage.waived_at = timezone.now()
    shortage.waiver_reason = reason.strip()
    shortage.save(update_fields=["status", "waived_by", "waived_at", "waiver_reason", "updated_at"])
    try:
        post_shortage_waiver(shortage, shortage.outstanding, entry_date=timezone.localdate(), user=user)
    except AccountingError as exc:
        raise RouteError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=shortage,
        details={"event": "waived", "amount": str(shortage.outstanding), "reason": reason},
    )
    return shortage


def _plain(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text
