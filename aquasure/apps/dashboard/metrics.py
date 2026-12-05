"""Read-only figures for the business dashboard.

Every function issues a fixed number of queries and returns plain values; nothing here writes.
Date ranges are inclusive. Lines are sorted by name.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import DecimalField, Exists, F, OuterRef, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.catalog.models import ProductVariant
from apps.core.numbers import ZERO
from apps.expenses.models import Expense, ExpenseStatus
from apps.inventory.models import StockBalance, WarehouseType
from apps.payments.models import CustomerPayment
from apps.production.models import BatchStatus, ProductionBatch, ProductionConsumption
from apps.purchases.models import PurchaseOrder, PurchaseReceipt, PurchaseReceiptItem, PurchaseStatus
from apps.route_sales.models import EmployeeShortage, ShortageStatus
from apps.sales.models import SalesInvoiceItem, SalesReturnItem

_DECIMAL = DecimalField(max_digits=18, decimal_places=3)

# Bottles are counted in units, as on the Stock in godown list; the size is already part of the name.
PRODUCT_UNIT = "units"


def _sum(field: str) -> Coalesce:
    return Coalesce(Sum(field), Value(ZERO), output_field=_DECIMAL)


@dataclass(frozen=True)
class QuantityLine:
    name: str
    unit: str
    quantity: Decimal


@dataclass(frozen=True)
class MadeLine:
    name: str
    unit: str
    planned: Decimal
    made: Decimal
    rejected: Decimal

    @property
    def shortfall(self) -> Decimal:
        return max(self.planned - self.made, ZERO)


@dataclass(frozen=True)
class MaterialUseLine:
    name: str
    unit: str
    planned: Decimal
    used: Decimal

    @property
    def overused(self) -> bool:
        return self.used > self.planned


@dataclass(frozen=True)
class StockLine:
    name: str
    unit: str
    quantity: Decimal
    below_minimum: bool


def period_ranges(today: date) -> dict[str, tuple[date, date]]:
    return {"today": (today, today), "month": (today.replace(day=1), today)}


def _variants(pks) -> dict[int, ProductVariant]:
    """Product sizes by id, loaded in one query with what ``str()`` needs."""
    return ProductVariant.objects.select_related("product", "capacity_unit").in_bulk(pks)


def stock_received(start: date, end: date) -> tuple[int, list[QuantityLine]]:
    """Receipts posted in the period and, per material, the quantity accepted into stock."""
    count = PurchaseReceipt.objects.filter(received_date__range=(start, end)).count()
    rows = (
        PurchaseReceiptItem.objects.filter(receipt__received_date__range=(start, end))
        .values(
            "purchase_item__raw_material",
            "purchase_item__raw_material__name",
            "purchase_item__raw_material__unit__symbol",
        )
        .annotate(quantity=_sum("accepted_qty"))
        .order_by("purchase_item__raw_material__name")
    )
    return count, [
        QuantityLine(
            row["purchase_item__raw_material__name"],
            row["purchase_item__raw_material__unit__symbol"],
            row["quantity"],
        )
        for row in rows
    ]


def _completed_batches(start: date, end: date):
    return ProductionBatch.objects.filter(status=BatchStatus.COMPLETED, production_date__range=(start, end))


def bottles_made(start: date, end: date) -> list[MadeLine]:
    rows = list(
        _completed_batches(start, end)
        .values("product_variant")
        .annotate(planned=_sum("planned_qty"), made=_sum("actual_qty"), rejected=_sum("rejected_qty"))
        .order_by()
    )
    variants = _variants(row["product_variant"] for row in rows)
    lines = [
        MadeLine(
            str(variants[row["product_variant"]]),
            PRODUCT_UNIT,
            row["planned"],
            row["made"],
            row["rejected"],
        )
        for row in rows
    ]
    return sorted(lines, key=lambda line: line.name)


def material_used(start: date, end: date) -> list[MaterialUseLine]:
    rows = (
        ProductionConsumption.objects.filter(
            batch__status=BatchStatus.COMPLETED, batch__production_date__range=(start, end)
        )
        .values("raw_material", "raw_material__name", "raw_material__unit__symbol")
        .annotate(planned=_sum("planned_qty"), used=_sum("actual_qty"))
        .order_by("raw_material__name")
    )
    return [
        MaterialUseLine(
            row["raw_material__name"], row["raw_material__unit__symbol"], row["planned"], row["used"]
        )
        for row in rows
    ]


def sales(start: date, end: date) -> tuple[Decimal, list[QuantityLine]]:
    """Net sales: invoiced less returned, by the same dates the sales report uses."""
    sold = (
        SalesInvoiceItem.objects.filter(invoice__invoice_date__range=(start, end))
        .values("product_variant")
        .annotate(quantity=_sum("quantity"), amount=_sum("line_total"))
        .order_by()
    )
    returned = (
        SalesReturnItem.objects.filter(sales_return__return_date__range=(start, end))
        .values("invoice_item__product_variant")
        .annotate(quantity=_sum("quantity"), amount=_sum("credit_amount"))
        .order_by()
    )
    quantities: dict[int, Decimal] = {}
    amount = ZERO
    for row in sold:
        quantities[row["product_variant"]] = quantities.get(row["product_variant"], ZERO) + row["quantity"]
        amount += row["amount"]
    for row in returned:
        key = row["invoice_item__product_variant"]
        quantities[key] = quantities.get(key, ZERO) - row["quantity"]
        amount -= row["amount"]
    variants = _variants(quantities)
    lines = [QuantityLine(str(variants[key]), PRODUCT_UNIT, quantity) for key, quantity in quantities.items()]
    return amount, sorted(lines, key=lambda line: line.name)


def money_received(start: date, end: date) -> Decimal:
    return CustomerPayment.objects.filter(payment_date__range=(start, end)).aggregate(total=_sum("amount"))[
        "total"
    ]


def stock_in_godown() -> list[StockLine]:
    """What is on hand in main warehouses, one line per item. Vehicle and damaged stock is excluded.

    An item with nothing left is listed only when it has a minimum level to stay above.
    """
    main = StockBalance.objects.filter(warehouse__warehouse_type=WarehouseType.MAIN)
    materials = (
        main.filter(raw_material__isnull=False)
        .values(
            "raw_material",
            "raw_material__name",
            "raw_material__unit__symbol",
            "raw_material__minimum_stock",
        )
        .annotate(quantity=_sum("quantity_on_hand"))
        .order_by()
    )
    products = list(
        main.filter(product_variant__isnull=False)
        .values("product_variant", "product_variant__min_stock")
        .annotate(quantity=_sum("quantity_on_hand"))
        .order_by()
    )
    variants = _variants(row["product_variant"] for row in products)
    lines = [
        StockLine(
            row["raw_material__name"],
            row["raw_material__unit__symbol"],
            row["quantity"],
            row["quantity"] < row["raw_material__minimum_stock"],
        )
        for row in materials
        if row["quantity"] or row["raw_material__minimum_stock"] > ZERO
    ]
    lines += [
        StockLine(
            str(variants[row["product_variant"]]),
            PRODUCT_UNIT,
            row["quantity"],
            row["quantity"] < row["product_variant__min_stock"],
        )
        for row in products
        if row["quantity"] or row["product_variant__min_stock"] > ZERO
    ]
    return sorted(lines, key=lambda line: line.name)


def needs_attention(user, today: date | None = None) -> list[tuple[str, int, str]]:
    """Counts of things waiting on someone, hidden when zero or when the user cannot open the list."""
    today = today or timezone.localdate()
    overused = ProductionConsumption.objects.filter(batch=OuterRef("pk"), actual_qty__gt=F("planned_qty"))
    checks = (
        (
            "Orders to suppliers waiting for approval",
            "purchases.view_purchaseorder",
            lambda: PurchaseOrder.objects.filter(status=PurchaseStatus.DRAFT).count(),
            "purchases:purchase_list",
        ),
        (
            "Expenses waiting for approval",
            "expenses.view_expense",
            lambda: Expense.objects.filter(status=ExpenseStatus.DRAFT).count(),
            "expenses:expense_list",
        ),
        (
            "Salesman shortages not cleared",
            "route_sales.view_employeeshortage",
            lambda: EmployeeShortage.objects.filter(status=ShortageStatus.OPEN).count(),
            "route_sales:shortage_list",
        ),
        (
            "Batches that used more material than planned",
            "production.view_productionbatch",
            lambda: _completed_batches(today.replace(day=1), today).filter(Exists(overused)).count(),
            "production:batch_list",
        ),
    )
    items = []
    for label, permission, count, url_name in checks:
        if not user.has_perm(permission):
            continue
        number = count()
        if number:
            items.append((label, number, url_name))
    return items
