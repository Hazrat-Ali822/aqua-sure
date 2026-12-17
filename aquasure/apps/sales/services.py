"""Sales workflow: orders, invoice posting and returns (SRS workflow 6.3; FR-032 to FR-037; AT-03, AT-04)."""

import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.posting import post_sales_invoice, post_sales_return
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.catalog.models import ContainerType, ProductVariant
from apps.catalog.services import get_effective_price
from apps.containers.models import ContainerTransactionType
from apps.containers.services import ContainerEntry, ContainerError, post_container_transactions
from apps.core.formats import show_date
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, is_whole, round_money, round_quantity
from apps.customers.models import Customer
from apps.inventory.models import MovementType, Warehouse, WarehouseType
from apps.inventory.services import StockError, StockLine, post_movement
from apps.payments.services import (
    PaymentError,
    PaymentInput,
    allocate,
    check_credit,
    lock_customer,
    oldest_first_plan,
    record_payment,
)

from .models import (
    OrderStatus,
    ReturnCondition,
    SalesChannel,
    SalesInvoice,
    SalesInvoiceItem,
    SalesOrder,
    SalesOrderItem,
    SalesReturn,
    SalesReturnItem,
)

ORDER_PREFIX = "SO"
INVOICE_PREFIX = "SI"
RETURN_PREFIX = "SR"


class SalesError(Exception):
    """A sales action that breaks a business rule; nothing is saved."""


def price_for(customer: Customer, variant: ProductVariant, on_date: date) -> Decimal:
    """The customer's price on ``on_date``: a customer-specific price, else their general price list."""
    price = get_effective_price(variant, on_date=on_date, price_type=customer.price_type, customer=customer)
    if price is None:
        raise SalesError(
            f"No {customer.get_price_type_display().lower()} price is set for {variant} on "
            f"{show_date(on_date)}. Add one under Prices first."
        )
    return price.unit_price


def require_whole_units(variant: ProductVariant, *quantities: Decimal) -> None:
    """Bottles and packs are counted one by one, so a size is sold and returned in whole units."""
    if not all(is_whole(quantity) for quantity in quantities):
        raise SalesError(f"{variant} is counted in whole units; enter a whole number.")


def container_type_of(variant: ProductVariant) -> ContainerType:
    if variant.container_type_id is None:
        raise SalesError(f"Set the container type of {variant} under Products before selling it.")
    return variant.container_type


# ---- Orders ---------------------------------------------------------------------------------------


def assign_order_number(order: SalesOrder) -> None:
    """Give a new order its number. Call inside the transaction that saves it."""
    if not order.order_number:
        order.order_number = next_document_number(ORDER_PREFIX)


def price_order_items(order: SalesOrder) -> None:
    """Copy the price in effect on the order date onto every line and total the order."""
    for item in order.items.select_related("product_variant"):
        item.unit_price = price_for(order.customer, item.product_variant, order.order_date)
        item.line_total = round_money(item.quantity * item.unit_price)
        item.save(update_fields=["unit_price", "line_total"])
    order.recalculate_total()
    order.save(update_fields=["total", "updated_at"])


def _locked_order(order: SalesOrder) -> SalesOrder:
    return SalesOrder.objects.select_for_update(of=("self",)).select_related("customer").get(pk=order.pk)


@transaction.atomic
def confirm_order(order: SalesOrder, *, user, request=None) -> SalesOrder:
    order = _locked_order(order)
    if order.status != OrderStatus.DRAFT:
        raise SalesError(f"Only draft orders can be confirmed; this one is {order.get_status_display()}.")
    if not order.items.exists():
        raise SalesError("Add at least one item before confirming.")
    if not order.customer.active:
        raise SalesError(f"{order.customer} is inactive.")
    price_order_items(order)
    order.status = OrderStatus.CONFIRMED
    order.confirmed_by = user
    order.confirmed_at = timezone.now()
    order.save(update_fields=["status", "confirmed_by", "confirmed_at", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=order,
        details={"total": str(order.total)},
    )
    return order


@transaction.atomic
def cancel_order(order: SalesOrder, *, user, reason: str, request=None) -> SalesOrder:
    order = _locked_order(order)
    if order.status not in (OrderStatus.DRAFT, OrderStatus.CONFIRMED):
        raise SalesError("An order that has deliveries, or is already closed, cannot be cancelled.")
    if order.items.filter(delivered_qty__gt=0).exists():
        raise SalesError("This order has deliveries and cannot be cancelled.")
    from apps.route_sales.models import DropStatus  # route_sales builds on sales, so import late

    if order.deliveries.filter(status=DropStatus.PLANNED).exists():
        raise SalesError("This order is planned on a load. Cancel the planned delivery first.")
    if not reason.strip():
        raise SalesError("Give a reason for cancelling.")
    order.status = OrderStatus.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED, actor=user, request=request, obj=order, details={"reason": reason}
    )
    return order


# ---- Invoices -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class InvoiceLine:
    product_variant: ProductVariant
    quantity: Decimal
    order_item: SalesOrderItem | None = None


@transaction.atomic
def post_invoice(
    *,
    customer: Customer,
    warehouse: Warehouse,
    lines: list[InvoiceLine],
    invoice_date: date,
    user,
    channel: str = SalesChannel.DIRECT,
    salesman=None,
    order: SalesOrder | None = None,
    prepaid: Decimal = ZERO,
    pay_in_full: bool = False,
    empties: list[tuple[ContainerType, int]] = (),
    handled_by=None,
    submission_key=None,
    notes: str = "",
    request=None,
) -> SalesInvoice:
    """Post an invoice for goods handed over now and take them out of ``warehouse``.

    ``prepaid`` is what the customer pays at the same time; the credit check counts it, and the
    caller records that payment in the same transaction. Each returnable unit sold also puts a
    container with the customer; ``empties`` are containers the customer hands back.
    """
    if submission_key is not None:
        existing = SalesInvoice.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    customer = lock_customer(customer)
    if not customer.active:
        raise SalesError(f"{customer} is inactive and cannot be invoiced.")
    if invoice_date > timezone.localdate():
        raise SalesError("The invoice date cannot be in the future.")
    if not lines:
        raise SalesError("Add at least one item.")

    order_items = {}
    if order is not None:
        order = _locked_order(order)
        if order.customer_id != customer.pk:
            raise SalesError(f"Order {order.order_number} belongs to another customer.")
        if not order.is_open:
            raise SalesError(f"Order {order.order_number} is {order.get_status_display().lower()}.")
        order_items = {item.pk: item for item in order.items.select_for_update()}

    priced, seen = [], set()
    for line in lines:
        variant, quantity = line.product_variant, round_quantity(line.quantity)
        if quantity <= 0:
            raise SalesError(f"{variant}: the quantity must be more than zero.")
        if variant.pk in seen:
            raise SalesError(f"{variant} appears twice; combine the quantities.")
        seen.add(variant.pk)
        require_whole_units(variant, quantity)
        order_item = None
        if line.order_item is not None:
            order_item = order_items.get(line.order_item.pk)
            if order_item is None or order_item.product_variant_id != variant.pk:
                raise SalesError(f"{variant}: the line does not match the order.")
            if quantity > order_item.outstanding_qty:
                raise SalesError(
                    f"{variant}: {quantity} is more than the {order_item.outstanding_qty} still to deliver "
                    "on the order."
                )
            unit_price = order_item.unit_price
        else:
            if not variant.active:
                raise SalesError(f"{variant} is inactive and cannot be sold.")
            unit_price = price_for(customer, variant, invoice_date)
        priced.append((variant, quantity, unit_price, order_item))

    total = round_money(sum((round_money(qty * price) for _, qty, price, _ in priced), ZERO))
    if pay_in_full:
        prepaid = total
    try:
        check_credit(customer, increase=total - round_money(prepaid))
    except PaymentError as exc:
        raise SalesError(str(exc)) from exc

    invoice = SalesInvoice.objects.create(
        invoice_number=next_document_number(INVOICE_PREFIX),
        customer=customer,
        order=order,
        channel=channel,
        salesman=salesman,
        warehouse=warehouse,
        invoice_date=invoice_date,
        due_date=invoice_date + timedelta(days=customer.payment_terms_days),
        total=total,
        cost_total=ZERO,
        notes=notes,
        posted_by=user,
        submission_key=submission_key,
    )
    try:
        movement = post_movement(
            movement_type=MovementType.SALE,
            warehouse=warehouse,
            lines=[StockLine(item=variant, qty_out=qty) for variant, qty, _, _ in priced],
            user=user,
            movement_date=invoice_date,
            source=invoice,
            source_number=invoice.invoice_number,
        )
    except StockError as exc:
        raise SalesError(str(exc)) from exc

    containers_given = defaultdict(int)
    stock_lines = list(movement.lines.order_by("id"))
    for (variant, qty, price, order_item), stock_line in zip(priced, stock_lines, strict=True):
        SalesInvoiceItem.objects.create(
            invoice=invoice,
            order_item=order_item,
            product_variant=variant,
            description=str(variant)[:200],
            quantity=qty,
            unit_price=price,
            line_total=round_money(qty * price),
            unit_cost=stock_line.unit_cost,
            cost_total=stock_line.total_cost,
        )
        invoice.cost_total += stock_line.total_cost
        if order_item is not None:
            order_item.delivered_qty += qty
            order_item.save(update_fields=["delivered_qty"])
        if variant.is_returnable:
            containers_given[container_type_of(variant)] += int(qty)
    invoice.save(update_fields=["cost_total", "updated_at"])
    try:
        post_sales_invoice(invoice, user=user)
    except AccountingError as exc:
        raise SalesError(str(exc)) from exc

    if order is not None:
        fulfilled = all(item.delivered_qty >= item.quantity for item in order_items.values())
        order.status = OrderStatus.DELIVERED if fulfilled else OrderStatus.PARTIALLY_DELIVERED
        order.save(update_fields=["status", "updated_at"])

    entries = [
        ContainerEntry(container_type, ContainerTransactionType.ISSUE, quantity)
        for container_type, quantity in containers_given.items()
    ] + [
        ContainerEntry(container_type, ContainerTransactionType.RETURN, quantity)
        for container_type, quantity in empties
        if quantity
    ]
    if entries:
        try:
            post_container_transactions(
                customer=customer,
                entries=entries,
                transaction_date=invoice_date,
                user=user,
                invoice=invoice,
                handled_by=handled_by,
            )
        except ContainerError as exc:
            raise SalesError(str(exc)) from exc

    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=invoice,
        details={
            "total": str(total),
            "warehouse": warehouse.code,
            "order": order.order_number if order else "",
        },
    )
    return invoice


@transaction.atomic
def post_counter_sale(
    *,
    customer: Customer,
    warehouse: Warehouse,
    lines: list[InvoiceLine],
    invoice_date: date,
    user,
    payment: PaymentInput | None,
    empties: list[tuple[ContainerType, int]] = (),
    pay_in_full: bool = False,
    submission_key: uuid.UUID,
    notes: str = "",
    request=None,
) -> SalesInvoice:
    """A direct sale at the plant: post the invoice and record what was paid against it.

    The payment is a separate receipt allocated to the invoice, not part of the revenue (FR-034).
    """
    existing = SalesInvoice.objects.filter(submission_key=submission_key).first()
    if existing is not None:
        return existing
    if warehouse.warehouse_type != WarehouseType.MAIN or not warehouse.active:
        raise SalesError("Counter sales are made from an active main warehouse.")
    paid = round_money(payment.amount) if payment is not None else ZERO
    invoice = post_invoice(
        customer=customer,
        warehouse=warehouse,
        lines=lines,
        invoice_date=invoice_date,
        user=user,
        prepaid=paid,
        pay_in_full=pay_in_full,
        empties=empties,
        submission_key=submission_key,
        notes=notes,
        request=request,
    )
    if pay_in_full:
        paid = invoice.total
        payment = replace(payment, amount=paid)
    if paid > invoice.total:
        raise SalesError(
            f"The amount received (PKR {paid:,.2f}) is more than the invoice total "
            f"(PKR {invoice.total:,.2f}). Record payments for older invoices separately."
        )
    if paid > 0:
        try:
            record_payment(
                customer=customer,
                payment=payment,
                payment_date=invoice_date,
                user=user,
                allocations=[(invoice, paid)],
                request=request,
            )
        except PaymentError as exc:
            raise SalesError(str(exc)) from exc
        invoice.refresh_from_db()
    return invoice


# ---- Returns --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReturnLine:
    invoice_item: SalesInvoiceItem
    quantity: Decimal
    condition: str
    warehouse: Warehouse


RETURN_LOCATION = {ReturnCondition.GOOD: WarehouseType.MAIN, ReturnCondition.DAMAGED: WarehouseType.DAMAGED}


def returned_so_far(invoice: SalesInvoice) -> dict[int, dict]:
    """Quantity, cost and credit already returned per invoice line."""
    rows = (
        SalesReturnItem.objects.filter(invoice_item__invoice=invoice)
        .values("invoice_item")
        .annotate(quantity=Sum("quantity"), cost=Sum("cost_amount"), credit=Sum("credit_amount"))
    )
    return {row["invoice_item"]: row for row in rows}


@transaction.atomic
def post_return(
    invoice: SalesInvoice,
    *,
    lines: list[ReturnLine],
    return_date: date,
    reason: str,
    user,
    submission_key: uuid.UUID,
    request=None,
) -> SalesReturn:
    """Take goods back against an invoice (FR-036).

    Good goods return to a main warehouse and damaged goods to a damaged-stock location, both at
    the cost they left at. The credit is applied to the invoice's balance first, then to the
    customer's oldest open invoices; the rest stays as customer credit. A returned full container
    also comes back from the customer.
    """
    existing = SalesReturn.objects.filter(submission_key=submission_key).first()
    if existing is not None:
        return existing
    customer = lock_customer(invoice.customer)
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    if not reason.strip():
        raise SalesError("Give the reason for the return.")
    if return_date < invoice.invoice_date or return_date > timezone.localdate():
        raise SalesError("The return date must be between the invoice date and today.")
    items = {item.pk: item for item in invoice.items.select_related("product_variant__container_type")}
    previous = returned_so_far(invoice)

    effective = []
    # Quantity, credit and cost taken by earlier returns plus earlier lines of this return.
    taken = {
        item_pk: {key: row[key] or ZERO for key in ("quantity", "credit", "cost")}
        for item_pk, row in previous.items()
    }
    for line in lines:
        quantity = round_quantity(line.quantity)
        if quantity == 0:
            continue
        item = items.get(line.invoice_item.pk)
        if item is None:
            raise SalesError("A return line does not belong to this invoice.")
        if quantity < 0:
            raise SalesError(f"{item.description}: quantities cannot be negative.")
        before = taken.setdefault(item.pk, {"quantity": ZERO, "credit": ZERO, "cost": ZERO})
        eligible = item.quantity - before["quantity"]
        if quantity > eligible:
            raise SalesError(
                f"{item.description}: {quantity} is more than the {eligible} that can still be returned."
            )
        require_whole_units(item.product_variant, quantity)
        if line.condition not in RETURN_LOCATION:
            raise SalesError("Choose the condition of the returned goods.")
        location = line.warehouse
        if location.warehouse_type != RETURN_LOCATION[line.condition] or not location.active:
            raise SalesError(
                "Good returns go back to an active main warehouse; damaged returns go to an active "
                "damaged-stock location."
            )
        if quantity == eligible:
            # The last units take exactly what is left, so the credits add up to the line total.
            credit = item.line_total - before["credit"]
            cost = item.cost_total - before["cost"]
        else:
            credit = round_money(quantity * item.unit_price)
            cost = round_money(quantity * item.unit_cost)
        before["quantity"] += quantity
        before["credit"] += credit
        before["cost"] += cost
        effective.append((item, quantity, line.condition, location, credit, cost))
    if not effective:
        raise SalesError("Enter the quantity returned for at least one item.")

    sales_return = SalesReturn.objects.create(
        return_number=next_document_number(RETURN_PREFIX),
        invoice=invoice,
        customer=customer,
        return_date=return_date,
        reason=reason.strip(),
        credit_amount=sum((credit for *_, credit, _ in effective), ZERO),
        posted_by=user,
        submission_key=submission_key,
    )
    if sales_return.credit_amount <= 0:
        raise SalesError("The returned goods have no value to credit.")

    by_location = defaultdict(list)
    containers_back = defaultdict(int)
    for item, quantity, condition, location, credit, cost in effective:
        SalesReturnItem.objects.create(
            sales_return=sales_return,
            invoice_item=item,
            quantity=quantity,
            condition=condition,
            warehouse=location,
            unit_cost=item.unit_cost,
            cost_amount=cost,
            credit_amount=credit,
        )
        by_location[location].append(StockLine(item=item.product_variant, qty_in=quantity, total_cost=cost))
        if item.product_variant.is_returnable:
            containers_back[container_type_of(item.product_variant)] += int(quantity)
    try:
        for location, stock_lines in by_location.items():
            post_movement(
                movement_type=MovementType.SALES_RETURN,
                warehouse=location,
                lines=stock_lines,
                user=user,
                movement_date=return_date,
                source=sales_return,
                source_number=sales_return.return_number,
            )
    except StockError as exc:
        raise SalesError(str(exc)) from exc
    try:
        post_sales_return(sales_return, user=user)
    except AccountingError as exc:
        raise SalesError(str(exc)) from exc
    if containers_back:
        try:
            post_container_transactions(
                customer=customer,
                entries=[
                    ContainerEntry(container_type, ContainerTransactionType.RETURN, quantity)
                    for container_type, quantity in containers_back.items()
                ],
                transaction_date=return_date,
                user=user,
                sales_return=sales_return,
            )
        except ContainerError as exc:
            raise SalesError(str(exc)) from exc

    # The credit pays this invoice first, then the customer's oldest open ones; the rest is kept.
    plan = oldest_first_plan(customer, sales_return.credit_amount, invoice)
    if plan:
        allocate(sales_return, plan, user=user, record=False)
        sales_return.refresh_from_db()
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=sales_return,
        details={"invoice": invoice.invoice_number, "credit": str(sales_return.credit_amount)},
    )
    return sales_return
