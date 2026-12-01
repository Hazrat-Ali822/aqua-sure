"""Financial statements built from posted journal lines only (SRS FR-063, AT-11)."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from apps.core.numbers import ZERO

from .models import Account, AccountType, JournalLine
from .services import account_totals, balance


@dataclass
class AccountAmount:
    account: Account
    amount: Decimal


@dataclass
class Group:
    title: str
    rows: list[AccountAmount] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((row.amount for row in self.rows), ZERO)


def _accounts(ids) -> list[Account]:
    return list(Account.objects.filter(pk__in=ids).order_by("code"))


@dataclass
class TrialBalanceRow:
    account: Account
    debit: Decimal
    credit: Decimal


def trial_balance(as_of: date) -> tuple[list[TrialBalanceRow], Decimal, Decimal]:
    """Each account's net balance in the debit or credit column; the two columns must agree."""
    totals = account_totals(end=as_of)
    rows = []
    for account in _accounts(totals):
        debit, credit = totals[account.pk]
        net = debit - credit
        if net:
            rows.append(TrialBalanceRow(account, net if net > 0 else ZERO, -net if net < 0 else ZERO))
    return (
        rows,
        sum((row.debit for row in rows), ZERO),
        sum((row.credit for row in rows), ZERO),
    )


def _grouped(totals, types: list[tuple[str, str]]) -> list[Group]:
    groups = {account_type: Group(title) for account_type, title in types}
    for account in _accounts(totals):
        group = groups.get(account.account_type)
        if group is None:
            continue
        amount = account.signed(*totals[account.pk])
        if amount:
            group.rows.append(AccountAmount(account, amount))
    return list(groups.values())


@dataclass
class ProfitAndLoss:
    revenue: Group
    cost_of_sales: Group
    expenses: Group

    @property
    def gross_profit(self) -> Decimal:
        return self.revenue.total - self.cost_of_sales.total

    @property
    def net_profit(self) -> Decimal:
        return self.gross_profit - self.expenses.total


def profit_and_loss(start: date, end: date) -> ProfitAndLoss:
    totals = account_totals(start=start, end=end)
    revenue, cost_of_sales, expenses = _grouped(
        totals,
        [
            (AccountType.REVENUE, "Revenue"),
            (AccountType.COST_OF_SALES, "Cost of sales"),
            (AccountType.EXPENSE, "Operating expenses"),
        ],
    )
    return ProfitAndLoss(revenue, cost_of_sales, expenses)


@dataclass
class BalanceSheet:
    assets: Group
    liabilities: Group
    equity: Group
    profit_to_date: Decimal

    @property
    def total_equity(self) -> Decimal:
        return self.equity.total + self.profit_to_date

    @property
    def total_liabilities_and_equity(self) -> Decimal:
        return self.liabilities.total + self.total_equity


def balance_sheet(as_of: date) -> BalanceSheet:
    """Assets = liabilities + equity, with all profit to date shown in equity (no year-end close yet)."""
    totals = account_totals(end=as_of)
    assets, liabilities, equity = _grouped(
        totals,
        [
            (AccountType.ASSET, "Assets"),
            (AccountType.LIABILITY, "Liabilities"),
            (AccountType.EQUITY, "Equity"),
        ],
    )
    profit = profit_and_loss(date.min, as_of).net_profit
    return BalanceSheet(assets, liabilities, equity, profit)


@dataclass
class LedgerRow:
    line: JournalLine
    running: Decimal


def account_ledger(account: Account, start: date, end: date) -> tuple[Decimal, list[LedgerRow], Decimal]:
    """Opening balance, the lines in the range with a running balance, and the closing balance."""
    opening = balance(account, end=start - timedelta(days=1))
    running = opening
    rows = []
    lines = (
        JournalLine.objects.filter(account=account, entry__entry_date__gte=start, entry__entry_date__lte=end)
        .select_related("entry", "customer", "supplier", "employee")
        .order_by("entry__entry_date", "entry_id", "id")
    )
    for line in lines:
        running += account.signed(line.debit, line.credit)
        rows.append(LedgerRow(line, running))
    return opening, rows, running
