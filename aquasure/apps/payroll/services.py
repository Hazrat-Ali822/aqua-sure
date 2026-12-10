"""Payroll preparation, approval and payment (SRS workflow 6.4, FR-049 to FR-056, FR-079)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounting.posting import post_payroll_accrual, post_payroll_payment, post_salary_advance
from apps.accounting.services import AccountingError, month_bounds
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.commission.models import CalculationStatus
from apps.commission.services import link_payroll_items
from apps.commission.services import payroll_items as commission_payroll_items
from apps.core.formats import show_date
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money
from apps.employees.models import WORKING_STATUSES, Employee
from apps.route_sales.models import EmployeeShortage, ShortageStatus

from .models import (
    EARNING_CATEGORIES,
    MANUAL_CATEGORIES,
    AdvanceStatus,
    ComponentType,
    ItemCategory,
    Payroll,
    PayrollItem,
    PayrollPeriod,
    PayrollStatus,
    SalaryAdvance,
    SalaryStructureLine,
)

PAYROLL_PREFIX = "PAY"
ADVANCE_PREFIX = "ADV"
BASIC_COMPONENT_CODE = "BASIC"
RECOVERY_CATEGORIES = (ItemCategory.SHORTAGE_RECOVERY, ItemCategory.ADVANCE_RECOVERY)
COMMISSION_CATEGORIES = (ItemCategory.COMMISSION, ItemCategory.COMMISSION_CLAWBACK)


class PayrollError(Exception):
    """A payroll action that breaks a business rule; nothing is saved."""


# ---- Periods and advances --------------------------------------------------------------------------


@transaction.atomic
def open_period(month: date, *, user) -> PayrollPeriod:
    """The payroll period for the calendar month containing ``month``."""
    start, end = month_bounds(month)
    period, _ = PayrollPeriod.objects.get_or_create(
        start_date=start, defaults={"name": f"{start:%Y-%m}", "end_date": end, "created_by": user}
    )
    return period


@transaction.atomic
def record_advance(
    *,
    employee: Employee,
    amount: Decimal,
    advance_date: date,
    paid_from,
    reason: str,
    user,
    submission_key=None,
    request=None,
) -> SalaryAdvance:
    """Pay a salary advance now; it is recovered through later payrolls."""
    if submission_key is not None:
        existing = SalaryAdvance.objects.filter(submission_key=submission_key).first()
        if existing is not None:
            return existing
    amount = round_money(amount)
    if amount <= 0:
        raise PayrollError("The advance must be more than zero.")
    if advance_date > timezone.localdate():
        raise PayrollError("The advance date cannot be in the future.")
    if employee.employment_status not in WORKING_STATUSES:
        raise PayrollError(f"{employee} is not a current employee.")
    if not (paid_from.is_cash and paid_from.active):
        raise PayrollError("Choose an active cash or bank account to pay from.")
    if not reason.strip():
        raise PayrollError("Give the reason for the advance.")
    advance = SalaryAdvance.objects.create(
        advance_number=next_document_number(ADVANCE_PREFIX),
        employee=employee,
        advance_date=advance_date,
        amount=amount,
        paid_from=paid_from,
        reason=reason.strip()[:255],
        paid_by=user,
        submission_key=submission_key,
    )
    try:
        post_salary_advance(advance, user=user)
    except AccountingError as exc:
        raise PayrollError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=advance,
        details={"amount": str(amount), "employee": employee.employee_code},
    )
    return advance


# ---- Drafts -----------------------------------------------------------------------------------------


def structure_for(employee: Employee, period: PayrollPeriod) -> list[SalaryStructureLine]:
    """Per component, the latest structure line in effect at any time during the period.

    Pay is not pro-rated: a change during the month takes effect for the whole month.
    """
    lines = (
        SalaryStructureLine.objects.filter(employee=employee, effective_from__lte=period.end_date)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=period.start_date))
        .select_related("component")
        .order_by("component_id", "-effective_from")
    )
    latest = {}
    for line in lines:
        latest.setdefault(line.component_id, line)
    return list(latest.values())


def automatic_items(payroll: Payroll) -> list[PayrollItem]:
    """Lines rebuilt from the salary structure and from approved commission not yet paid."""
    items = []
    for line in structure_for(payroll.employee, payroll.period):
        component = line.component
        if component.component_type == ComponentType.EARNING:
            category = (
                ItemCategory.BASIC if component.code == BASIC_COMPONENT_CODE else ItemCategory.ALLOWANCE
            )
        else:
            category = ItemCategory.OTHER_DEDUCTION
        items.append(
            PayrollItem(
                payroll=payroll,
                category=category,
                description=component.name,
                amount=line.amount,
                automatic=True,
                component=component,
            )
        )
    return items + commission_payroll_items(payroll)


def save_automatic_items(payroll: Payroll) -> None:
    items = automatic_items(payroll)
    for item in items:
        item.save()
    link_payroll_items(items)


def recalculate(payroll: Payroll) -> None:
    earnings = deductions = ZERO
    for item in payroll.items.all():
        if item.category in EARNING_CATEGORIES:
            earnings += item.amount
        else:
            deductions += item.amount
    payroll.total_earnings = earnings
    payroll.total_deductions = deductions
    payroll.net_pay = earnings - deductions
    payroll.save(update_fields=["total_earnings", "total_deductions", "net_pay", "updated_at"])


def _locked(payroll: Payroll) -> Payroll:
    return Payroll.objects.select_for_update().select_related("employee", "period").get(pk=payroll.pk)


def _require_draft(payroll: Payroll) -> None:
    if payroll.status != PayrollStatus.DRAFT:
        raise PayrollError(
            f"{payroll.payroll_number} is {payroll.get_status_display().lower()}; approved payrolls are not "
            "changed. Put any correction in a later payroll."
        )


@transaction.atomic
def prepare_payrolls(period: PayrollPeriod, *, user, request=None) -> list[Payroll]:
    """Create draft payrolls for current employees with no payroll yet who have a salary structure
    for the period or approved commission waiting to be paid."""
    period = PayrollPeriod.objects.select_for_update().get(pk=period.pk)
    already = Payroll.objects.filter(period=period).values_list("employee_id", flat=True)
    has_structure = Q(salary_lines__effective_from__lte=period.end_date) & (
        Q(salary_lines__effective_to__isnull=True) | Q(salary_lines__effective_to__gte=period.start_date)
    )
    has_commission = Q(
        commissions__status=CalculationStatus.APPROVED,
        commissions__payroll_item__isnull=True,
        commissions__period__start_date__lte=period.start_date,
    )
    employees = (
        Employee.objects.filter(employment_status__in=WORKING_STATUSES)
        .filter(has_structure | has_commission)
        .exclude(pk__in=already)
        .distinct()
        .order_by("full_name")
    )
    created = []
    for employee in employees:
        payroll = Payroll.objects.create(
            payroll_number=next_document_number(PAYROLL_PREFIX),
            employee=employee,
            period=period,
            prepared_by=user,
        )
        save_automatic_items(payroll)
        recalculate(payroll)
        created.append(payroll)
    if created:
        record_event(
            AuditEvent.Action.RECORD_CREATED,
            actor=user,
            request=request,
            obj=period,
            details={"event": "payrolls prepared", "count": len(created)},
        )
    return created


@transaction.atomic
def rebuild_draft(payroll: Payroll, *, user, request=None) -> Payroll:
    """Refresh the automatic lines from the current salary structure and approved commission.
    Lines HR added by hand and recoveries are kept."""
    payroll = _locked(payroll)
    _require_draft(payroll)
    payroll.items.filter(automatic=True).delete()
    save_automatic_items(payroll)
    recalculate(payroll)
    record_event(
        AuditEvent.Action.RECORD_UPDATED,
        actor=user,
        request=request,
        obj=payroll,
        details={"event": "rebuilt"},
    )
    return payroll


@dataclass(frozen=True)
class ManualLine:
    category: str
    description: str
    amount: Decimal


def open_recoverables(employee: Employee):
    """Valued shortages and advances still owed by the employee."""
    shortages = [
        shortage
        for shortage in EmployeeShortage.objects.filter(
            employee=employee, status=ShortageStatus.OPEN
        ).order_by("id")
        if shortage.outstanding > 0
    ]
    advances = list(SalaryAdvance.objects.filter(employee=employee, status=AdvanceStatus.OPEN).order_by("id"))
    return shortages, advances


@transaction.atomic
def update_draft(
    payroll: Payroll,
    *,
    amounts: dict[int, Decimal],
    new_lines: list[ManualLine],
    shortage_recoveries: dict[int, Decimal],
    advance_recoveries: dict[int, Decimal],
    user,
    request=None,
) -> Payroll:
    """Change line amounts (zero removes a line), add bonus, overtime or other lines, and set how
    much of each open shortage and advance this payroll recovers."""
    payroll = _locked(payroll)
    _require_draft(payroll)
    items = {item.pk: item for item in payroll.items.exclude(category__in=RECOVERY_CATEGORIES)}
    for item_id, value in amounts.items():
        item = items.get(item_id)
        if item is None:
            raise PayrollError("A line does not belong to this payroll.")
        value = round_money(value)
        if value < 0:
            raise PayrollError("Amounts cannot be negative.")
        if item.category in COMMISSION_CATEGORIES and value != item.amount:
            raise PayrollError(
                "Commission lines come from the approved commission and cannot be changed here."
            )
        if value == 0:
            item.delete()
        elif value != item.amount:
            item.amount = value
            item.save(update_fields=["amount"])
    for line in new_lines:
        amount = round_money(line.amount)
        if line.category not in MANUAL_CATEGORIES:
            raise PayrollError("Choose bonus, overtime, other earning or other deduction for a new line.")
        if amount <= 0 or not line.description.strip():
            raise PayrollError("A new line needs a description and an amount above zero.")
        PayrollItem.objects.create(
            payroll=payroll, category=line.category, description=line.description.strip()[:255], amount=amount
        )

    payroll.items.filter(category__in=RECOVERY_CATEGORIES).delete()
    shortages, advances = open_recoverables(payroll.employee)
    by_id = {("shortage", s.pk): s for s in shortages} | {("advance", a.pk): a for a in advances}
    for kind, values in (("shortage", shortage_recoveries), ("advance", advance_recoveries)):
        for record_id, value in values.items():
            value = round_money(value)
            if value == 0:
                continue
            record = by_id.get((kind, record_id))
            if record is None:
                raise PayrollError(f"The {kind} is not open for this employee.")
            if value < 0 or value > record.outstanding:
                raise PayrollError(f"{record}: recover between 0 and {record.outstanding:,.2f}.")
            PayrollItem.objects.create(
                payroll=payroll,
                category=ItemCategory.SHORTAGE_RECOVERY
                if kind == "shortage"
                else ItemCategory.ADVANCE_RECOVERY,
                description=f"Recovery of {record}",
                amount=value,
                shortage=record if kind == "shortage" else None,
                advance=record if kind == "advance" else None,
            )
    recalculate(payroll)
    record_event(
        AuditEvent.Action.RECORD_UPDATED,
        actor=user,
        request=request,
        obj=payroll,
        details={"net_pay": str(payroll.net_pay)},
    )
    return payroll


# ---- Approval and payment ---------------------------------------------------------------------------


def _apply_recoveries(payroll: Payroll) -> None:
    """Lock and reduce the shortages and advances this payroll recovers (FR-079)."""
    shortage_amounts, advance_amounts = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for item in payroll.items.filter(category__in=RECOVERY_CATEGORIES):
        if item.shortage_id:
            shortage_amounts[item.shortage_id] += item.amount
        else:
            advance_amounts[item.advance_id] += item.amount
    for shortage in (
        EmployeeShortage.objects.select_for_update().filter(pk__in=shortage_amounts).order_by("pk")
    ):
        amount = shortage_amounts[shortage.pk]
        if shortage.employee_id != payroll.employee_id or shortage.status != ShortageStatus.OPEN:
            raise PayrollError(f"{shortage} is no longer open for recovery.")
        if amount > shortage.outstanding:
            raise PayrollError(f"{shortage}: only {shortage.outstanding:,.2f} is still outstanding.")
        shortage.recovered_amount += amount
        if shortage.outstanding == 0:
            shortage.status = ShortageStatus.RECOVERED
        shortage.save(update_fields=["recovered_amount", "status", "updated_at"])
    for advance in SalaryAdvance.objects.select_for_update().filter(pk__in=advance_amounts).order_by("pk"):
        amount = advance_amounts[advance.pk]
        if advance.employee_id != payroll.employee_id or advance.status != AdvanceStatus.OPEN:
            raise PayrollError(f"{advance} is no longer open for recovery.")
        if amount > advance.outstanding:
            raise PayrollError(f"{advance}: only {advance.outstanding:,.2f} is still outstanding.")
        advance.recovered_amount += amount
        if advance.outstanding == 0:
            advance.status = AdvanceStatus.RECOVERED
        advance.save(update_fields=["recovered_amount", "status", "updated_at"])


@transaction.atomic
def approve_payroll(payroll: Payroll, *, user, request=None) -> Payroll:
    """Freeze the payroll, apply its recoveries and post the payroll accrual (FR-055)."""
    payroll = _locked(payroll)
    _require_draft(payroll)
    if not payroll.items.exists():
        raise PayrollError("The payroll has no lines.")
    recalculate(payroll)
    if payroll.net_pay < 0:
        raise PayrollError("Deductions are more than earnings. Reduce the recoveries or deductions.")
    _apply_recoveries(payroll)
    payroll.status = PayrollStatus.APPROVED
    payroll.approved_by = user
    payroll.approved_at = timezone.now()
    payroll.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    try:
        post_payroll_accrual(payroll, user=user)
    except AccountingError as exc:
        raise PayrollError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=payroll,
        details={"net_pay": str(payroll.net_pay), "earnings": str(payroll.total_earnings)},
    )
    return payroll


@transaction.atomic
def pay_payroll(payroll: Payroll, *, paid_from, payment_date: date, user, request=None) -> Payroll:
    """Record the salary payment. A payroll is paid exactly once (FR-056)."""
    payroll = _locked(payroll)
    if payroll.status == PayrollStatus.PAID:
        raise PayrollError(f"{payroll.payroll_number} has already been paid.")
    if payroll.status != PayrollStatus.APPROVED:
        raise PayrollError("Only an approved payroll can be paid.")
    if not (paid_from.is_cash and paid_from.active):
        raise PayrollError("Choose an active cash or bank account to pay from.")
    if payment_date > timezone.localdate() or payment_date < payroll.accrual_date:
        raise PayrollError(
            f"The payment date must be between {show_date(payroll.accrual_date)}, when the payroll is "
            "booked, and today."
        )
    payroll.status = PayrollStatus.PAID
    payroll.paid_from = paid_from
    payroll.payment_date = payment_date
    payroll.paid_by = user
    payroll.paid_at = timezone.now()
    payroll.save(update_fields=["status", "paid_from", "payment_date", "paid_by", "paid_at", "updated_at"])
    try:
        post_payroll_payment(payroll, user=user)
    except AccountingError as exc:
        raise PayrollError(str(exc)) from exc
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=payroll,
        details={"event": "paid", "net_pay": str(payroll.net_pay), "paid_from": paid_from.code},
    )
    return payroll
