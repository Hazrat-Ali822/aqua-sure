"""Figures for the owner's "Profit and production" page and the dashboard card.

Money comes only from ``profit_and_loss()``, so the profit always equals the accountant's
Profit and loss report for the same month.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Sum

from apps.accounting.reports import Group, profit_and_loss
from apps.catalog.models import ProductVariant
from apps.core.numbers import ZERO, round_money
from apps.production.models import BatchStatus, ProductionBatch
from apps.sales.models import SalesInvoiceItem, SalesReturnItem

MONTHS_OFFERED = 12


# ---- Month ------------------------------------------------------------------------------------------


def _month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def _month_end(start: date) -> date:
    return start.replace(day=calendar.monthrange(start.year, start.month)[1])


def month_choices(today: date) -> list[tuple[str, str]]:
    """This month and the 11 before it, newest first, as ("2026-12", "December 2026")."""
    choices = []
    year, month = today.year, today.month
    for _ in range(MONTHS_OFFERED):
        start = _month_start(year, month)
        choices.append((f"{start:%Y-%m}", f"{start:%B %Y}"))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return choices


def month_range(value: str | None, today: date) -> tuple[date, date]:
    """First and last day of the chosen month; anything not offered in the picker means this month."""
    offered = {choice for choice, _label in month_choices(today)}
    if value in offered:
        year, month = (int(part) for part in value.split("-"))
        start = _month_start(year, month)
    else:
        start = today.replace(day=1)
    return start, _month_end(start)


# ---- Section 1: money ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class MoneyLine:
    name: str
    amount: Decimal


@dataclass(frozen=True)
class MonthSummary:
    sales: Decimal
    cost_of_sales: Decimal
    cost_of_sales_lines: list[MoneyLine]
    other_costs: Decimal
    other_cost_lines: list[MoneyLine]
    profit: Decimal

    @property
    def is_loss(self) -> bool:
        return self.profit < 0

    @property
    def profit_amount(self) -> Decimal:
        """The profit or loss without its sign; the page says "Profit" or "Loss" in words."""
        return abs(self.profit)


def _lines(group: Group) -> list[MoneyLine]:
    return [MoneyLine(row.account.name, row.amount) for row in group.rows]


def month_summary(start: date, end: date) -> MonthSummary:
    statement = profit_and_loss(start, end)
    other_cost_lines = sorted(_lines(statement.expenses), key=lambda line: (-line.amount, line.name))
    return MonthSummary(
        sales=statement.revenue.total,
        cost_of_sales=statement.cost_of_sales.total,
        cost_of_sales_lines=_lines(statement.cost_of_sales),
        other_costs=statement.expenses.total,
        other_cost_lines=other_cost_lines,
        profit=statement.net_profit,
    )


# ---- Section 2: bottles made --------------------------------------------------------------------------


@dataclass(frozen=True)
class BatchRow:
    batch: ProductionBatch
    why_fewer: str


@dataclass(frozen=True)
class BatchRows:
    rows: list[BatchRow] = field(default_factory=list)

    def _total(self, name: str) -> Decimal:
        return sum((getattr(row.batch, name) or ZERO for row in self.rows), ZERO)

    @property
    def total_planned(self) -> Decimal:
        return self._total("planned_qty")

    @property
    def total_made(self) -> Decimal:
        return self._total("actual_qty")

    @property
    def total_good(self) -> Decimal:
        return self._total("accepted_qty")

    @property
    def total_bad(self) -> Decimal:
        return self._total("rejected_qty")

    @property
    def total_material_cost(self) -> Decimal:
        return self._total("material_cost")


def _why_fewer(batch: ProductionBatch) -> str:
    if not batch.shortfall_reason:
        return "—"
    reason = batch.get_shortfall_reason_display()
    return f"{reason}: {batch.shortfall_note}" if batch.shortfall_note else reason


def batch_rows(start: date, end: date) -> BatchRows:
    """Completed batches made in the month, newest first."""
    batches = (
        ProductionBatch.objects.filter(status=BatchStatus.COMPLETED, production_date__range=(start, end))
        .select_related("product_variant__product", "product_variant__capacity_unit")
        .order_by("-production_date", "-batch_number")
    )
    return BatchRows([BatchRow(batch, _why_fewer(batch)) for batch in batches])


# ---- Section 3: bottles sold ----------------------------------------------------------------------------


@dataclass(frozen=True)
class ProductLine:
    name: str
    quantity: Decimal | None
    sales: Decimal
    cost: Decimal

    @property
    def earned(self) -> Decimal:
        return self.sales - self.cost


@dataclass(frozen=True)
class ProductSales:
    lines: list[ProductLine]
    # Sales income and costs in the ledger that are not on an invoice line (for example a manual
    # journal to other income, or production losses). None when the products already add up.
    other: ProductLine | None

    def _all(self) -> list[ProductLine]:
        return [*self.lines, *([self.other] if self.other else [])]

    @property
    def total_quantity(self) -> Decimal:
        return sum((line.quantity for line in self.lines), ZERO)

    @property
    def total_sales(self) -> Decimal:
        return sum((line.sales for line in self._all()), ZERO)

    @property
    def total_cost(self) -> Decimal:
        return sum((line.cost for line in self._all()), ZERO)

    @property
    def total_earned(self) -> Decimal:
        return self.total_sales - self.total_cost


OTHER_SALES_LABEL = "Other sales income and costs (not by product)"


def product_sales(start: date, end: date, summary: MonthSummary | None = None) -> ProductSales:
    """Bottles sold per product, net of returns (the same rule as the Sales and profit report).

    A last line makes the totals equal Section 1's money from sales and cost of bottles sold.
    """
    summary = summary or month_summary(start, end)
    figures: dict[int, list[Decimal]] = {}
    sold = (
        SalesInvoiceItem.objects.filter(invoice__invoice_date__range=(start, end))
        .values("product_variant")
        .annotate(qty=Sum("quantity"), amount=Sum("line_total"), cost=Sum("cost_total"))
        .order_by()
    )
    for row in sold:
        figures[row["product_variant"]] = [row["qty"], row["amount"], row["cost"]]
    returned = (
        SalesReturnItem.objects.filter(sales_return__return_date__range=(start, end))
        .values("invoice_item__product_variant")
        .annotate(qty=Sum("quantity"), amount=Sum("credit_amount"), cost=Sum("cost_amount"))
        .order_by()
    )
    for row in returned:
        entry = figures.setdefault(row["invoice_item__product_variant"], [ZERO, ZERO, ZERO])
        entry[0] -= row["qty"]
        entry[1] -= row["amount"]
        entry[2] -= row["cost"]
    variants = ProductVariant.objects.select_related("product", "capacity_unit").in_bulk(figures)
    lines = sorted(
        (
            ProductLine(str(variants[pk]), qty, round_money(amount), round_money(cost))
            for pk, (qty, amount, cost) in figures.items()
        ),
        key=lambda line: (-line.sales, line.name),
    )
    by_product = ProductSales(lines, None)
    other_sales = summary.sales - by_product.total_sales
    other_cost = summary.cost_of_sales - by_product.total_cost
    if other_sales or other_cost:
        return ProductSales(lines, ProductLine(OTHER_SALES_LABEL, None, other_sales, other_cost))
    return by_product
