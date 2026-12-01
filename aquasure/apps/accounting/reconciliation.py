"""Ledger-to-source reconciliation (SRS AT-11, Sprint 5 exit condition).

Each control account is compared with the business records it summarises. A difference means
something changed one side without the other and must be investigated before a period closes.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import F, Q, Sum

from apps.core.numbers import ZERO, round_money
from apps.expenses.models import Expense, ExpenseStatus, PaymentMode
from apps.inventory.models import MovementType, StockBalance, StockMovementLine
from apps.payments.models import CustomerPayment, PaymentMethod, SupplierPayment
from apps.payroll.models import AdvanceStatus, Payroll, PayrollStatus, SalaryAdvance
from apps.route_sales.models import EmployeeShortage, LoadStatus, ShortageStatus
from apps.sales.models import SalesInvoice, SalesReturn

from .models import JournalLine
from .services import balance


@dataclass(frozen=True)
class ReconciliationCheck:
    name: str
    ledger: Decimal
    source: Decimal
    source_label: str

    @property
    def difference(self) -> Decimal:
        return self.ledger - self.source

    @property
    def ok(self) -> bool:
        return self.difference == 0


def _total(queryset, expression) -> Decimal:
    return round_money(queryset.aggregate(value=Sum(expression))["value"] or ZERO)


def stock_value(*, products: bool) -> Decimal:
    return _total(StockBalance.objects.filter(product_variant__isnull=not products), F("total_value"))


def receivables() -> Decimal:
    """Open invoice balances less unapplied receipts and return credits, for all customers."""
    owed = _total(SalesInvoice.objects.all(), F("total") - F("settled_amount"))
    unapplied = _total(CustomerPayment.objects.all(), F("amount") - F("allocated_amount"))
    credits = _total(SalesReturn.objects.all(), F("credit_amount") - F("allocated_amount"))
    return owed - unapplied - credits


def payables() -> Decimal:
    """Goods received into stock (payable on receipt) less payments made to suppliers."""
    received = _total(
        StockMovementLine.objects.filter(movement__movement_type=MovementType.PURCHASE_RECEIPT),
        F("total_cost"),
    )
    return received - _total(SupplierPayment.objects.all(), F("amount"))


def salesman_cash() -> Decimal:
    """Cash collected on route drops of loads whose cash is not yet settled (BR-014), less
    approved expenses the salesmen paid from it."""
    collected = _total(
        CustomerPayment.objects.filter(method=PaymentMethod.CASH, drop__isnull=False).filter(
            ~Q(drop__load__status=LoadStatus.SETTLED)
        ),
        F("amount"),
    )
    spent = _total(
        Expense.objects.filter(payment_mode=PaymentMode.ROUTE_CASH, status=ExpenseStatus.APPROVED).filter(
            ~Q(load__status=LoadStatus.SETTLED)
        ),
        F("amount"),
    )
    return collected - spent


def expenses_payable() -> Decimal:
    return _total(
        Expense.objects.filter(status=ExpenseStatus.APPROVED, payment_mode=PaymentMode.UNPAID, is_paid=False),
        F("amount"),
    )


def open_shortages() -> Decimal:
    return _total(
        EmployeeShortage.objects.filter(status=ShortageStatus.OPEN), F("amount") - F("recovered_amount")
    )


def payroll_payable() -> Decimal:
    return _total(Payroll.objects.filter(status=PayrollStatus.APPROVED), F("net_pay"))


def open_advances() -> Decimal:
    return _total(
        SalaryAdvance.objects.filter(status=AdvanceStatus.OPEN), F("amount") - F("recovered_amount")
    )


def run_checks() -> list[ReconciliationCheck]:
    totals = JournalLine.objects.aggregate(debit=Sum("debit"), credit=Sum("credit"))
    return [
        ReconciliationCheck(
            "Total debits and credits",
            round_money(totals["debit"] or ZERO),
            round_money(totals["credit"] or ZERO),
            "Total credits",
        ),
        ReconciliationCheck(
            "Finished goods inventory",
            balance("finished_goods_inventory"),
            stock_value(products=True),
            "Stock on hand value: products",
        ),
        ReconciliationCheck(
            "Raw material inventory",
            balance("raw_material_inventory"),
            stock_value(products=False),
            "Stock on hand value: materials and packaging",
        ),
        ReconciliationCheck(
            "Work in process", balance("work_in_process"), ZERO, "Completed batches leave nothing in process"
        ),
        ReconciliationCheck(
            "Accounts receivable",
            balance("accounts_receivable"),
            receivables(),
            "Open invoices less unapplied receipts and return credits",
        ),
        ReconciliationCheck(
            "Accounts payable",
            balance("accounts_payable"),
            payables(),
            "Goods received at net cost less supplier payments",
        ),
        ReconciliationCheck(
            "Salesman cash in hand",
            balance("salesman_cash"),
            salesman_cash(),
            "Cash collected on loads not yet settled, less route expenses",
        ),
        ReconciliationCheck(
            "Expenses payable",
            balance("expenses_payable"),
            expenses_payable(),
            "Approved expenses not yet paid",
        ),
        ReconciliationCheck(
            "Employee receivable - shortages",
            balance("employee_shortages"),
            open_shortages(),
            "Open salesman shortages less payroll recoveries",
        ),
        ReconciliationCheck(
            "Employee salary advances",
            balance("employee_advances"),
            open_advances(),
            "Advances paid less payroll recoveries",
        ),
        ReconciliationCheck(
            "Payroll payable", balance("payroll_payable"), payroll_payable(), "Approved payrolls not yet paid"
        ),
    ]
