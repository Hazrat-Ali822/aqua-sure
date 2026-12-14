"""Decimal rounding rules (SRS BR-001: never binary floating point for money or quantities)."""

from decimal import ROUND_HALF_UP, Decimal

MONEY_STEP = Decimal("0.01")
COST_STEP = Decimal("0.0001")
QUANTITY_STEP = Decimal("0.001")
ZERO = Decimal("0")


def round_money(value: Decimal) -> Decimal:
    """PKR amounts, rounded half up to paisa."""
    return Decimal(value).quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def round_cost(value: Decimal) -> Decimal:
    """Unit costs keep four decimal places so totals of many units stay accurate."""
    return Decimal(value).quantize(COST_STEP, rounding=ROUND_HALF_UP)


def round_quantity(value: Decimal) -> Decimal:
    return Decimal(value).quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP)


def is_whole(value: Decimal) -> bool:
    """True for 2 and 2.000, false for 2.5."""
    return Decimal(value) == Decimal(value).to_integral_value()
