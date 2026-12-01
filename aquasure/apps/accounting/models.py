"""Chart of accounts, accounting periods and the double-entry journal (SRS FR-057 to FR-061, ERD 4.10).

Posted journal entries are immutable (FR-059): a mistake in a manual journal is corrected by a
reversal entry, and a mistake in a business document is corrected by that document's own
correction (for example a sales return), which posts its own journal.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.fields import MONEY, CodeField
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO


class AccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    COST_OF_SALES = "cost_of_sales", "Cost of sales"
    EXPENSE = "expense", "Expense"


# Accounts whose balance normally sits on the debit side.
DEBIT_NORMAL_TYPES = frozenset({AccountType.ASSET, AccountType.COST_OF_SALES, AccountType.EXPENSE})
PROFIT_AND_LOSS_TYPES = frozenset({AccountType.REVENUE, AccountType.COST_OF_SALES, AccountType.EXPENSE})


class PartyType(models.TextChoices):
    CUSTOMER = "customer", "Customer"
    SUPPLIER = "supplier", "Supplier"
    EMPLOYEE = "employee", "Employee"


class Account(TimeStampedModel):
    """One ledger account. A control account keeps a sub-ledger: every line names its party."""

    code = CodeField(help_text="For example 1100. Accounts are listed in code order.")
    name = models.CharField(max_length=120)
    account_type = models.CharField(max_length=20, choices=AccountType.choices)
    party_type = models.CharField(
        "sub-ledger",
        max_length=20,
        choices=PartyType.choices,
        blank=True,
        help_text="For control accounts only: every posting names a customer, supplier or employee.",
    )
    is_cash = models.BooleanField(
        "cash or bank account", default=False, help_text="Money can be paid from or received into it."
    )
    # Accounts that business documents post to (stock, receivables, payables, payroll). Manual
    # journals cannot touch them, so they always reconcile to their sub-ledgers.
    system_controlled = models.BooleanField(default=False, editable=False)
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(account_type__in=AccountType.values), name="accounting_account_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(party_type="") | Q(party_type__in=PartyType.values),
                name="accounting_account_party_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(is_cash=False) | Q(account_type=AccountType.ASSET, party_type=""),
                name="accounting_cash_account_is_plain_asset",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def clean(self):
        if self.is_cash and (self.account_type != AccountType.ASSET or self.party_type):
            raise ValidationError(
                {"is_cash": "A cash or bank account is an asset account without a sub-ledger."}
            )

    @property
    def debit_normal(self) -> bool:
        return self.account_type in DEBIT_NORMAL_TYPES

    def signed(self, debit: Decimal, credit: Decimal) -> Decimal:
        """The balance on this account's normal side."""
        return debit - credit if self.debit_normal else credit - debit


class PostingKey(models.TextChoices):
    """The accounts that business documents post to (ERD section 7). Approved by the accountant."""

    CASH_IN_HAND = "cash_in_hand", "Cash in hand (office)"
    BANK = "bank", "Bank"
    MOBILE_WALLET = "mobile_wallet", "Mobile wallet"
    SALESMAN_CASH = "salesman_cash", "Salesman cash in hand"
    ACCOUNTS_RECEIVABLE = "accounts_receivable", "Accounts receivable"
    EMPLOYEE_SHORTAGES = "employee_shortages", "Employee receivable - shortages"
    EMPLOYEE_ADVANCES = "employee_advances", "Employee salary advances"
    RAW_MATERIAL_INVENTORY = "raw_material_inventory", "Raw material inventory"
    FINISHED_GOODS_INVENTORY = "finished_goods_inventory", "Finished goods inventory"
    WORK_IN_PROCESS = "work_in_process", "Work in process"
    ACCOUNTS_PAYABLE = "accounts_payable", "Accounts payable"
    EXPENSES_PAYABLE = "expenses_payable", "Expenses payable"
    PAYROLL_PAYABLE = "payroll_payable", "Payroll payable"
    OPENING_BALANCE_EQUITY = "opening_balance_equity", "Opening balance equity"
    SALES_REVENUE = "sales_revenue", "Sales revenue"
    SALES_RETURNS = "sales_returns", "Sales returns"
    INVENTORY_GAINS = "inventory_gains", "Inventory gains"
    COST_OF_GOODS_SOLD = "cost_of_goods_sold", "Cost of goods sold"
    PRODUCTION_LOSSES = "production_losses", "Production losses"
    INVENTORY_LOSSES = "inventory_losses", "Inventory losses"
    SALARIES = "salaries", "Salaries and wages"
    COMMISSION = "commission", "Sales commission"
    SHORTAGE_WRITE_OFFS = "shortage_write_offs", "Shortage write-offs"
    CASH_OVER_SHORT = "cash_over_short", "Cash over and short"


class PostingAccount(models.Model):
    """Which account each posting rule uses. Seeded with the chart; changed only by migrations."""

    key = models.CharField(max_length=40, choices=PostingKey.choices, unique=True)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["key"]
        default_permissions = ("view",)

    def __str__(self) -> str:
        return f"{self.get_key_display()}: {self.account}"


class PeriodStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class AccountingPeriod(TimeStampedModel):
    """One calendar month. Nothing posts into a closed period (FR-060)."""

    name = models.CharField(max_length=20, unique=True)
    start_date = models.DateField(unique=True)
    end_date = models.DateField(unique=True)
    status = models.CharField(max_length=10, choices=PeriodStatus.choices, default=PeriodStatus.OPEN)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    reopened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reopened_at = models.DateTimeField(null=True, blank=True)
    reopen_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-start_date"]
        default_permissions = ("view",)
        permissions = [
            ("close_accountingperiod", "Can close accounting periods"),
            ("reopen_accountingperiod", "Can reopen closed accounting periods"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=PeriodStatus.values), name="accounting_period_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(start_date__lte=F("end_date")), name="accounting_period_dates_ordered"
            ),
            models.CheckConstraint(
                condition=Q(status=PeriodStatus.OPEN) | Q(closed_by__isnull=False, closed_at__isnull=False),
                name="accounting_closed_period_has_closer",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_open(self) -> bool:
        return self.status == PeriodStatus.OPEN


class EntryKind(models.TextChoices):
    SYSTEM = "system", "Business document"
    MANUAL = "manual", "Manual journal"


class JournalEntry(ImmutableModel):
    """A posted, balanced journal entry. Never edited or deleted (FR-058, FR-059)."""

    entry_number = models.CharField(max_length=20, unique=True, editable=False)
    entry_date = models.DateField(db_index=True)
    period = models.ForeignKey(AccountingPeriod, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField(max_length=10, choices=EntryKind.choices)
    description = models.CharField(max_length=255)
    # The business document that caused this entry, as "app_label.model" and its primary key.
    source_type = models.CharField(max_length=60, blank=True)
    source_id = models.CharField(max_length=40, blank=True)
    source_number = models.CharField(max_length=30, blank=True)
    # One entry per source event (for example "sales.salesinvoice:12"), so nothing posts twice.
    posting_key = models.CharField(max_length=100, null=True, blank=True, unique=True, editable=False)
    reversal_of = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    total_amount = models.DecimalField(**MONEY)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_at = models.DateTimeField(default=timezone.now, editable=False)
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-entry_date", "-id"]
        default_permissions = ("view", "add")
        verbose_name_plural = "journal entries"
        permissions = [
            ("reverse_journalentry", "Can reverse manual journal entries"),
            ("view_financial_reports", "Can view financial reports and reconciliation"),
        ]
        indexes = [models.Index(fields=["source_type", "source_id"], name="accounting_entry_source_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=EntryKind.values), name="accounting_entry_kind_valid"
            ),
            models.CheckConstraint(condition=Q(total_amount__gt=0), name="accounting_entry_total_positive"),
        ]

    def __str__(self) -> str:
        return self.entry_number


PARTY_FIELDS = ("customer", "supplier", "employee")


class JournalLine(ImmutableModel):
    """One debit or one credit. Control-account lines name their party."""

    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    description = models.CharField(max_length=255, blank=True)
    debit = models.DecimalField(**MONEY, default=ZERO)
    credit = models.DecimalField(**MONEY, default=ZERO)
    customer = models.ForeignKey(
        "customers.Customer", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    supplier = models.ForeignKey(
        "suppliers.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    employee = models.ForeignKey(
        "employees.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=(Q(debit__gt=0) & Q(credit=0)) | (Q(credit__gt=0) & Q(debit=0)),
                name="accounting_line_debit_xor_credit",
            ),
            models.CheckConstraint(
                condition=Q(customer__isnull=True, supplier__isnull=True)
                | Q(customer__isnull=True, employee__isnull=True)
                | Q(supplier__isnull=True, employee__isnull=True),
                name="accounting_line_one_party",
            ),
        ]

    def __str__(self) -> str:
        side = f"Dr {self.debit:,.2f}" if self.debit else f"Cr {self.credit:,.2f}"
        return f"{self.account.code} {side}"

    @property
    def party(self):
        return self.customer or self.supplier or self.employee
