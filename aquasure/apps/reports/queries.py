"""Reusable report queries shared between reports and the dashboard."""

from decimal import Decimal

from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce

from apps.core.numbers import ZERO
from apps.payments.models import CustomerPayment
from apps.sales.models import SalesInvoice, SalesReturn

_AMOUNT = DecimalField(max_digits=16, decimal_places=3)


def _sum_positive(model, amount_field: str, applied_field: str) -> Decimal:
    """Sum of ``amount - applied`` over rows where something is still unapplied."""
    return model.objects.filter(**{f"{amount_field}__gt": F(applied_field)}).aggregate(
        value=Coalesce(Sum(F(amount_field) - F(applied_field)), Value(ZERO), output_field=_AMOUNT)
    )["value"]


def total_receivable() -> Decimal:
    """Money customers owe: open invoices less unapplied receipts and return credits.

    Agrees with the balance in the receivables ageing report.
    """
    return (
        _sum_positive(SalesInvoice, "total", "settled_amount")
        - _sum_positive(CustomerPayment, "amount", "allocated_amount")
        - _sum_positive(SalesReturn, "credit_amount", "allocated_amount")
    )
