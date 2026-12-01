"""The only code that writes to the general ledger (SRS FR-058 to FR-061, BR-004, BR-009).

``post_journal`` validates and posts one balanced entry inside the caller's transaction, so a
business document and its journal are saved together or not at all. Each source event has a
``posting_key``; posting it again returns the entry already posted instead of a duplicate.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, models, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.suppliers.models import Supplier

from .models import (
    Account,
    AccountingPeriod,
    EntryKind,
    JournalEntry,
    JournalLine,
    PartyType,
    PeriodStatus,
    PostingAccount,
)

ENTRY_PREFIX = "JE"
ENTRY_SEQUENCE = "accounting_journal_number_seq"
DESCRIPTION_MAX_LENGTH = 255
PARTY_TYPES = {Customer: PartyType.CUSTOMER, Supplier: PartyType.SUPPLIER, Employee: PartyType.EMPLOYEE}


class AccountingError(Exception):
    """A posting that breaks an accounting rule; nothing is saved."""


def pkr(value: Decimal) -> str:
    return f"PKR {value:,.2f}"


@dataclass(frozen=True)
class Line:
    """One requested journal line. ``party`` is the customer, supplier or employee of a control account."""

    account: Account
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    description: str = ""
    party: models.Model | None = None


def debit(account: Account, amount: Decimal, *, party=None, description: str = "") -> Line:
    return Line(account=account, debit=amount, party=party, description=description)


def credit(account: Account, amount: Decimal, *, party=None, description: str = "") -> Line:
    return Line(account=account, credit=amount, party=party, description=description)


def account_for(key: str) -> Account:
    """The account a posting rule uses (ERD section 7)."""
    mapping = PostingAccount.objects.select_related("account").filter(key=key).first()
    if mapping is None:
        raise AccountingError(f"No account is set up for the posting rule '{key}'.")
    return mapping.account


# ---- Periods --------------------------------------------------------------------------------------


def month_bounds(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


def period_for(day: date) -> AccountingPeriod:
    """The monthly period containing ``day``, created open the first time it is needed."""
    start, end = month_bounds(day)
    period = AccountingPeriod.objects.filter(start_date=start).first()
    if period is not None:
        return period
    try:
        with transaction.atomic():
            return AccountingPeriod.objects.create(name=f"{start:%Y-%m}", start_date=start, end_date=end)
    except IntegrityError:
        # Another posting created it at the same moment.
        return AccountingPeriod.objects.get(start_date=start)


def _hold_open(period: AccountingPeriod) -> None:
    """Check the period is open and that no later month is closed, and keep it so until this
    transaction ends. Closed months always run unbroken from the first month, so a posting can
    never change the balances of a closed month by landing in an earlier one.

    On PostgreSQL a shared row lock on this and every later period lets many postings run
    together while ``close_period`` and ``reopen_period`` (which take exclusive locks) wait for
    them, so nothing lands in a month as it closes.
    """
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT name, status FROM accounting_accountingperiod WHERE start_date >= %s "
                "ORDER BY start_date FOR SHARE",
                [period.start_date],
            )
            rows = cursor.fetchall()
    else:
        rows = list(
            AccountingPeriod.objects.filter(start_date__gte=period.start_date)
            .order_by("start_date")
            .values_list("name", "status")
        )
    closed = [name for name, status in rows if status == PeriodStatus.CLOSED]
    if closed:
        raise AccountingError(
            f"The books are closed up to {closed[-1]}, so nothing can be posted in {period.name}. "
            "Post in an open month, or ask the owner to reopen the closed months."
        )


def next_entry_number() -> str:
    """The next journal number.

    Business documents take gap-free numbers from a locked counter row. Almost every posting
    also creates a journal, so if journals used such a row too, postings would queue on it and
    could deadlock against other counters taken in a different order (for example a route drop
    takes JE then RCT while a counter receipt takes RCT then JE). On PostgreSQL journal numbers
    therefore come from a database sequence, which locks nothing; a rolled-back posting leaves
    a gap in journal numbers only. SQLite, used for tests and quick runs, has one writer at a
    time and keeps the counter row.
    """
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval(%s)", [ENTRY_SEQUENCE])
            (value,) = cursor.fetchone()
        return f"{ENTRY_PREFIX}-{value:06d}"
    return next_document_number(ENTRY_PREFIX)


# ---- Posting -----------------------------------------------------------------------------------------


def _party_fields(line: Line) -> dict:
    fields = {"customer": None, "supplier": None, "employee": None}
    party = line.party
    account = line.account
    if party is None:
        if account.party_type:
            raise AccountingError(
                f"{account} keeps a {account.get_party_type_display().lower()} sub-ledger; "
                "each line needs one."
            )
        return fields
    party_type = PARTY_TYPES.get(type(party))
    if party_type is None:
        raise AccountingError("A journal line party must be a customer, a supplier or an employee.")
    if account.party_type != party_type:
        raise AccountingError(f"{account} does not keep a {party_type.label.lower()} sub-ledger.")
    fields[party_type.value] = party
    return fields


@transaction.atomic
def post_journal(
    *,
    entry_date: date,
    description: str,
    lines: list[Line],
    user,
    kind: str = EntryKind.SYSTEM,
    source: models.Model | None = None,
    source_number: str = "",
    posting_key: str | None = None,
    reversal_of: JournalEntry | None = None,
    submission_key=None,
) -> JournalEntry | None:
    """Post one balanced entry, or raise ``AccountingError`` and post nothing.

    Zero lines are dropped. A business document whose lines are all zero posts nothing and
    returns ``None``; a manual journal must have amounts.
    """
    if posting_key is not None:
        existing = JournalEntry.objects.filter(posting_key=posting_key).first()
        if existing is not None:
            return existing
    if submission_key is not None:
        existing = JournalEntry.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing

    effective = []
    for line in lines:
        amount_debit, amount_credit = round_money(line.debit), round_money(line.credit)
        if amount_debit < 0 or amount_credit < 0:
            raise AccountingError("Debit and credit amounts cannot be negative.")
        if amount_debit and amount_credit:
            raise AccountingError("A journal line is either a debit or a credit, not both.")
        if amount_debit or amount_credit:
            effective.append((line, amount_debit, amount_credit))
    if not effective:
        if kind == EntryKind.SYSTEM:
            return None
        raise AccountingError("Enter at least one debit and one credit.")

    total_debit = sum((amount for _, amount, _ in effective), ZERO)
    total_credit = sum((amount for _, _, amount in effective), ZERO)
    if total_debit != total_credit:
        raise AccountingError(
            f"Debits ({pkr(total_debit)}) and credits ({pkr(total_credit)}) must be equal (AT-09)."
        )

    rows = []
    for line, amount_debit, amount_credit in effective:
        account = line.account
        if not account.active:
            raise AccountingError(f"{account} is inactive and cannot be posted to.")
        if kind == EntryKind.MANUAL and account.system_controlled:
            raise AccountingError(
                f"{account} is kept by business documents (stock, invoices, payroll) and cannot be used "
                "in a manual journal."
            )
        rows.append(
            JournalLine(
                account=account,
                description=line.description[:DESCRIPTION_MAX_LENGTH],
                debit=amount_debit,
                credit=amount_credit,
                **_party_fields(line),
            )
        )

    period = period_for(entry_date)
    _hold_open(period)
    entry = JournalEntry.objects.create(
        entry_number=next_entry_number(),
        entry_date=entry_date,
        period=period,
        kind=kind,
        description=description.strip()[:DESCRIPTION_MAX_LENGTH],
        source_type=source._meta.label_lower if source is not None else "",
        source_id=str(source.pk) if source is not None else "",
        source_number=source_number,
        posting_key=posting_key,
        reversal_of=reversal_of,
        total_amount=total_debit,
        posted_by=user,
        submission_key=submission_key,
    )
    for row in rows:
        row.entry = entry
    JournalLine.objects.bulk_create(rows)
    return entry


def source_key(document: models.Model, event: str = "") -> str:
    """A posting key for one event of one document, for example ``sales.salesinvoice:12``."""
    key = f"{document._meta.label_lower}:{document.pk}"
    return f"{key}:{event}" if event else key


@transaction.atomic
def post_manual_journal(
    *, entry_date: date, description: str, lines: list[Line], user, submission_key=None, request=None
) -> JournalEntry:
    if not description.strip():
        raise AccountingError("Describe what the journal is for.")
    already = JournalEntry.objects.filter(submission_key=submission_key).first() if submission_key else None
    if already is not None:
        return already
    entry = post_journal(
        entry_date=entry_date,
        description=description,
        lines=lines,
        user=user,
        kind=EntryKind.MANUAL,
        submission_key=submission_key,
    )
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=entry,
        details={"total": str(entry.total_amount), "lines": len(lines)},
    )
    return entry


@transaction.atomic
def reverse_journal(
    entry: JournalEntry, *, reversal_date: date, reason: str, user, request=None
) -> JournalEntry:
    """Post the exact opposite of a manual journal (FR-059, AT-10)."""
    entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
    if entry.kind != EntryKind.MANUAL:
        raise AccountingError(
            "Entries posted by business documents are corrected through the document itself (for "
            "example a sales return), not reversed here."
        )
    if entry.reversal_of_id is not None:
        raise AccountingError("A reversal cannot itself be reversed. Post a new journal instead.")
    if JournalEntry.objects.filter(reversal_of=entry).exists():
        raise AccountingError(f"{entry.entry_number} has already been reversed.")
    if not reason.strip():
        raise AccountingError("Give the reason for the reversal.")
    if reversal_date < entry.entry_date:
        raise AccountingError("The reversal date cannot be before the date of the original entry.")
    lines = [
        Line(
            account=line.account,
            debit=line.credit,
            credit=line.debit,
            description=line.description,
            party=line.party,
        )
        for line in entry.lines.select_related("account", "customer", "supplier", "employee")
    ]
    reversal = post_journal(
        entry_date=reversal_date,
        description=f"Reversal of {entry.entry_number}: {reason.strip()}",
        lines=lines,
        user=user,
        kind=EntryKind.MANUAL,
        source=entry,
        source_number=entry.entry_number,
        reversal_of=entry,
    )
    record_event(
        AuditEvent.Action.RECORD_REVERSED,
        actor=user,
        request=request,
        obj=entry,
        details={"reversal": reversal.entry_number, "reason": reason.strip()},
    )
    return reversal


# ---- Period close and reopen ---------------------------------------------------------------------


@transaction.atomic
def close_period(period: AccountingPeriod, *, user, request=None) -> AccountingPeriod:
    """Close a month after it has ended. Postings in progress finish first (see ``_hold_open``)."""
    period = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
    if not period.is_open:
        raise AccountingError(f"{period.name} is already closed.")
    if period.end_date >= timezone.localdate():
        raise AccountingError(f"{period.name} can be closed only after it ends.")
    earlier_open = (
        AccountingPeriod.objects.filter(start_date__lt=period.start_date, status=PeriodStatus.OPEN)
        .order_by("start_date")
        .first()
    )
    if earlier_open is not None:
        raise AccountingError(f"Close {earlier_open.name} first. Months are closed in order.")
    period.status = PeriodStatus.CLOSED
    period.closed_by = user
    period.closed_at = timezone.now()
    period.save(update_fields=["status", "closed_by", "closed_at", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=period,
        details={"event": "period closed"},
    )
    return period


@transaction.atomic
def reopen_period(period: AccountingPeriod, *, user, reason: str, request=None) -> AccountingPeriod:
    """Controlled reopening (FR-060): owner permission, a reason, and an audit event."""
    period = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
    if period.is_open:
        raise AccountingError(f"{period.name} is already open.")
    later_closed = (
        AccountingPeriod.objects.filter(start_date__gt=period.start_date, status=PeriodStatus.CLOSED)
        .order_by("-start_date")
        .first()
    )
    if later_closed is not None:
        raise AccountingError(f"Reopen {later_closed.name} first. Months are reopened from the latest.")
    if not reason.strip():
        raise AccountingError("Give the reason for reopening the period.")
    period.status = PeriodStatus.OPEN
    period.reopened_by = user
    period.reopened_at = timezone.now()
    period.reopen_reason = reason.strip()[:500]
    period.save(update_fields=["status", "reopened_by", "reopened_at", "reopen_reason", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_UPDATED,
        actor=user,
        request=request,
        obj=period,
        details={"event": "period reopened", "reason": period.reopen_reason},
    )
    return period


# ---- Balances ----------------------------------------------------------------------------------------


def account_totals(
    *, start: date | None = None, end: date | None = None
) -> dict[int, tuple[Decimal, Decimal]]:
    """Total debits and credits per account id for entries dated within ``start``..``end``."""
    lines = JournalLine.objects.all()
    if start is not None:
        lines = lines.filter(entry__entry_date__gte=start)
    if end is not None:
        lines = lines.filter(entry__entry_date__lte=end)
    rows = lines.values("account").annotate(debit=Sum("debit"), credit=Sum("credit")).order_by()
    return {row["account"]: (row["debit"] or ZERO, row["credit"] or ZERO) for row in rows}


def balance(account: Account | str, *, party=None, end: date | None = None) -> Decimal:
    """Balance of an account (or posting rule key) on its normal side, optionally for one party."""
    if isinstance(account, str):
        account = account_for(account)
    lines = JournalLine.objects.filter(account=account)
    if party is not None:
        party_type = PARTY_TYPES.get(type(party))
        if party_type is None:
            raise AccountingError("A party must be a customer, a supplier or an employee.")
        lines = lines.filter(**{party_type.value: party})
    if end is not None:
        lines = lines.filter(entry__entry_date__lte=end)
    totals = lines.aggregate(debit=Sum("debit"), credit=Sum("credit"))
    return account.signed(totals["debit"] or ZERO, totals["credit"] or ZERO)
