"""Commission calculation and approval (SRS FR-051 to FR-054, AT-08)."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, round_money
from apps.employees.models import Employee
from apps.payments.models import CustomerPayment
from apps.payroll.models import ItemCategory, Payroll, PayrollItem, PayrollPeriod
from apps.sales.models import SalesInvoiceItem, SalesReturnItem

from .models import (
    CalculationStatus,
    CommissionAssignment,
    CommissionBasis,
    CommissionCalculation,
    CommissionLine,
    CommissionPlan,
    RuleType,
)

CALCULATION_PREFIX = "COM"


def plain(value: Decimal) -> str:
    """2.5000 as 2.5 and 500.0000 as 500."""
    return format(value.normalize(), "f")


class CommissionError(Exception):
    """A commission action that breaks a business rule; nothing is saved."""


@dataclass
class Source:
    """One sale or collection with its basis under the plan in force on its date."""

    plan: CommissionPlan
    date: date
    description: str
    basis: Decimal
    quantity: Decimal
    variant_id: int | None = None
    invoice_item: SalesInvoiceItem | None = None
    payment: CustomerPayment | None = None


@dataclass
class PlanRun:
    plan: CommissionPlan
    sources: list[Source] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((source.basis for source in self.sources), ZERO)


def _plan_on(assignments: list[CommissionAssignment], day: date) -> CommissionPlan | None:
    for assignment in assignments:
        if assignment.effective_from <= day and (
            assignment.effective_to is None or day <= assignment.effective_to
        ):
            return assignment.plan
    return None


def _invoice_basis(plan, item) -> tuple[Decimal, Decimal] | None:
    """(basis, quantity) of an invoice line under the plan, or None if the plan does not count it."""
    if plan.basis == CommissionBasis.INVOICE_VALUE:
        return item.line_total, item.quantity
    if plan.basis == CommissionBasis.GROSS_PROFIT:
        return item.line_total - item.cost_total, item.quantity
    if plan.basis == CommissionBasis.PRODUCT_QUANTITY:
        return item.quantity, item.quantity
    if plan.basis == CommissionBasis.DELIVERED_QUANTITY and hasattr(item.invoice, "drop"):
        return item.quantity, item.quantity
    return None


def _return_basis(plan, item) -> tuple[Decimal, Decimal] | None:
    if plan.basis == CommissionBasis.INVOICE_VALUE:
        return -item.credit_amount, -item.quantity
    if plan.basis == CommissionBasis.GROSS_PROFIT:
        return -(item.credit_amount - item.cost_amount), -item.quantity
    if plan.basis == CommissionBasis.PRODUCT_QUANTITY:
        return -item.quantity, -item.quantity
    if plan.basis == CommissionBasis.DELIVERED_QUANTITY and hasattr(item.invoice_item.invoice, "drop"):
        return -item.quantity, -item.quantity
    return None


def collect_sources(employee: Employee, period: PayrollPeriod) -> dict[int, PlanRun]:
    """Every sale and collection of the salesman up to the period end that is not yet commissioned
    and falls in one of the salesman's plan assignments, grouped by the plan in force on its date.
    Returns are handled separately: they follow the line they reverse (``_reversal_lines``)."""
    assignments = list(
        CommissionAssignment.objects.filter(employee=employee, effective_from__lte=period.end_date)
        .select_related("plan")
        .order_by("effective_from")
    )
    runs: dict[int, PlanRun] = {}
    if not assignments:
        return runs
    earliest = assignments[0].effective_from

    def add(day, plan_basis, **kwargs):
        plan = _plan_on(assignments, day)
        if plan is None:
            return
        values = plan_basis(plan)
        if values is None:
            return
        basis, quantity = values
        runs.setdefault(plan.pk, PlanRun(plan)).sources.append(
            Source(plan=plan, date=day, basis=basis, quantity=quantity, **kwargs)
        )

    invoice_items = (
        SalesInvoiceItem.objects.filter(
            invoice__salesman=employee,
            invoice__invoice_date__gte=earliest,
            invoice__invoice_date__lte=period.end_date,
        )
        .exclude(pk__in=CommissionLine.objects.filter(invoice_item__isnull=False).values("invoice_item"))
        .select_related("invoice__drop", "product_variant")
        .order_by("invoice__invoice_date", "id")
    )
    for item in invoice_items:
        add(
            item.invoice.invoice_date,
            lambda plan, item=item: _invoice_basis(plan, item),
            description=f"{item.invoice.invoice_number}: {item.description}",
            variant_id=item.product_variant_id,
            invoice_item=item,
        )
    payments = (
        CustomerPayment.objects.filter(
            collected_by=employee, payment_date__gte=earliest, payment_date__lte=period.end_date
        )
        .exclude(pk__in=CommissionLine.objects.filter(payment__isnull=False).values("payment"))
        .select_related("customer")
        .order_by("payment_date", "id")
    )
    for payment in payments:
        add(
            payment.payment_date,
            lambda plan, payment=payment: (
                (payment.amount, ZERO) if plan.basis == CommissionBasis.COLLECTED_AMOUNT else None
            ),
            description=f"{payment.payment_number}: collected from {payment.customer.name}",
            payment=payment,
        )
    return runs


def _line_rule(rules, source: Source, total: Decimal):
    """The winning per-line rule: tier covers the period total, product matches (product rules
    first at equal priority), lowest priority number."""
    candidates = [
        rule
        for rule in rules
        if rule.rule_type != RuleType.TARGET_BONUS
        and rule.covers(total)
        and (rule.product_variant_id is None or rule.product_variant_id == source.variant_id)
    ]
    candidates.sort(key=lambda rule: (rule.priority, rule.product_variant_id is None, rule.pk))
    return candidates[0] if candidates else None


def _amount(rule, source: Source) -> Decimal:
    if rule.rule_type == RuleType.PERCENTAGE:
        return round_money(source.basis * rule.rate / Decimal("100"))
    return round_money(source.quantity * rule.rate)


def _reversal_lines(
    calculation: CommissionCalculation, employee: Employee, period: PayrollPeriod, new_lines: dict
) -> list[CommissionLine]:
    """Each return not yet reversed takes back the commission paid on the returned share of the
    original line, under that line's own plan, basis and rate (FR-054). ``new_lines`` maps invoice
    line ids to lines calculated in this run; older lines are read from the database.

    A return of goods that earned no commission line is skipped."""
    returns = (
        SalesReturnItem.objects.filter(
            invoice_item__invoice__salesman=employee, sales_return__return_date__lte=period.end_date
        )
        .exclude(pk__in=CommissionLine.objects.filter(return_item__isnull=False).values("return_item"))
        .select_related("sales_return", "invoice_item__invoice__drop")
        .order_by("sales_return__return_date", "id")
    )
    returns = list(returns)
    saved = {
        line.invoice_item_id: line
        for line in CommissionLine.objects.filter(
            invoice_item_id__in=[item.invoice_item_id for item in returns]
        ).select_related("plan", "rule")
    }
    lines = []
    for item in returns:
        original = new_lines.get(item.invoice_item_id) or saved.get(item.invoice_item_id)
        if original is None:
            continue
        values = _return_basis(original.plan, item)
        if values is None:
            continue
        basis, quantity = values
        share = basis / original.basis_amount if original.basis_amount else ZERO
        lines.append(
            CommissionLine(
                calculation=calculation,
                plan=original.plan,
                rule=original.rule,
                rule_text=(
                    f"Reversal at {original.rule_text}"
                    if original.amount
                    else "No commission was earned on the sale"
                )[:120],
                return_item=item,
                source_date=item.sales_return.return_date,
                description=f"{item.sales_return.return_number}: return of {item.invoice_item.description}"[
                    :255
                ],
                basis_amount=basis,
                quantity=quantity,
                rate=original.rate,
                amount=round_money(original.amount * share),
            )
        )
    return lines


def _lines_for(calculation: CommissionCalculation, run: PlanRun) -> list[CommissionLine]:
    """Sales and collections under one plan. The plan's tier is decided by their period total."""
    rules = list(run.plan.rules.filter(active=True).select_related("product_variant"))
    total = run.total
    lines = []
    for source in sorted(run.sources, key=lambda s: s.date):
        line = CommissionLine(
            calculation=calculation,
            plan=run.plan,
            invoice_item=source.invoice_item,
            payment=source.payment,
            source_date=source.date,
            description=source.description[:255],
            basis_amount=source.basis,
            quantity=source.quantity,
        )
        rule = _line_rule(rules, source, total)
        if rule is None:
            line.amount = ZERO
            line.rule_text = "No rule matched"
        else:
            line.rule, line.rate, line.amount = rule, rule.rate, _amount(rule, source)
            line.rule_text = f"{rule.get_rule_type_display()} {plain(rule.rate)}"[:120]
        lines.append(line)
    bonus = next(
        (rule for rule in rules if rule.rule_type == RuleType.TARGET_BONUS and rule.covers(total)), None
    )
    if bonus is not None:
        lines.append(
            CommissionLine(
                calculation=calculation,
                plan=run.plan,
                rule=bonus,
                rule_text=f"Target bonus for a period total of {total:,.2f}"[:120],
                description=f"{run.plan.name}: target bonus",
                basis_amount=total,
                rate=bonus.rate,
                amount=round_money(bonus.rate),
            )
        )
    return lines


@transaction.atomic
def calculate(
    employee: Employee, period: PayrollPeriod, *, user, request=None
) -> CommissionCalculation | None:
    """Create or refresh the draft calculation for one salesman and period."""
    calculation = (
        CommissionCalculation.objects.select_for_update().filter(employee=employee, period=period).first()
    )
    if calculation is not None and calculation.status != CalculationStatus.DRAFT:
        raise CommissionError(f"{calculation.calculation_number} is approved and cannot be recalculated.")
    if calculation is not None:
        calculation.lines.all().delete()
    runs = collect_sources(employee, period)
    if calculation is None:
        calculation = CommissionCalculation(employee=employee, period=period)
    # Every plan's sales first, so a return can find its line whatever plan it was earned under.
    lines = [line for run in runs.values() for line in _lines_for(calculation, run)]
    new_lines = {line.invoice_item_id: line for line in lines if line.invoice_item_id}
    lines += _reversal_lines(calculation, employee, period, new_lines)
    if not lines and calculation.pk is None:
        return None
    if calculation.pk is None:
        calculation.calculation_number = next_document_number(CALCULATION_PREFIX)
    calculation.calculated_by = user
    calculation.calculated_at = timezone.now()
    calculation.save()
    for line in lines:
        line.calculation = calculation
    CommissionLine.objects.bulk_create(lines)
    calculation.amount = sum((line.amount for line in lines), ZERO)
    calculation.save(update_fields=["amount", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_UPDATED,
        actor=user,
        request=request,
        obj=calculation,
        details={"event": "calculated", "lines": len(lines), "amount": str(calculation.amount)},
    )
    return calculation


def calculate_period(period: PayrollPeriod, *, user, request=None) -> list[CommissionCalculation]:
    """Calculate every salesman with a plan assignment that starts by the period end."""
    employees = Employee.objects.filter(commission_assignments__effective_from__lte=period.end_date).filter(
        Q(commission_assignments__effective_to__isnull=True)
        | Q(commission_assignments__effective_to__gte=period.start_date)
    )
    results = []
    for employee in employees.distinct().order_by("full_name"):
        existing = CommissionCalculation.objects.filter(employee=employee, period=period).first()
        if existing is not None and existing.status != CalculationStatus.DRAFT:
            continue
        calculation = calculate(employee, period, user=user, request=request)
        if calculation is not None:
            results.append(calculation)
    return results


@transaction.atomic
def approve_calculation(calculation: CommissionCalculation, *, user, request=None) -> CommissionCalculation:
    calculation = CommissionCalculation.objects.select_for_update().get(pk=calculation.pk)
    if calculation.status != CalculationStatus.DRAFT:
        raise CommissionError(f"{calculation.calculation_number} is already approved.")
    calculation.status = CalculationStatus.APPROVED
    calculation.approved_by = user
    calculation.approved_at = timezone.now()
    calculation.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_APPROVED,
        actor=user,
        request=request,
        obj=calculation,
        details={"amount": str(calculation.amount)},
    )
    return calculation


# ---- Payroll ----------------------------------------------------------------------------------------


def payroll_items(payroll: Payroll) -> list[PayrollItem]:
    """Approved commission of this and earlier periods that no payroll pays yet (workflow 6.4)."""
    pending = CommissionCalculation.objects.filter(
        employee=payroll.employee,
        status=CalculationStatus.APPROVED,
        period__start_date__lte=payroll.period.start_date,
        payroll_item__isnull=True,
    ).select_related("period")
    items = []
    for calculation in pending.order_by("period__start_date"):
        if not calculation.amount:
            continue
        positive = calculation.amount > 0
        item = PayrollItem(
            payroll=payroll,
            category=ItemCategory.COMMISSION if positive else ItemCategory.COMMISSION_CLAWBACK,
            description=f"Commission {calculation.calculation_number} ({calculation.period.name})",
            amount=abs(calculation.amount),
            automatic=True,
        )
        item.calculation = calculation
        items.append(item)
    return items


def link_payroll_items(items: list[PayrollItem]) -> None:
    """After the items are saved, record which payroll line pays each calculation."""
    for item in items:
        calculation = getattr(item, "calculation", None)
        if calculation is not None:
            CommissionCalculation.objects.filter(pk=calculation.pk, payroll_item__isnull=True).update(
                payroll_item=item
            )
