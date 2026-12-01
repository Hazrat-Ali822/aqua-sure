"""Payroll controls (Sprint 5 exit condition; FR-049 to FR-056, FR-079)."""

from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.accounting.reconciliation import run_checks
from apps.accounting.services import account_for, balance, credit, debit, post_journal, source_key
from apps.core.tests import factories
from apps.employees.models import EmploymentStatus
from apps.payroll.models import (
    AdvanceStatus,
    ItemCategory,
    Payroll,
    PayrollStatus,
    SalaryComponent,
    SalaryStructureLine,
)
from apps.payroll.services import (
    ManualLine,
    PayrollError,
    approve_payroll,
    open_period,
    pay_payroll,
    prepare_payrolls,
    rebuild_draft,
    record_advance,
    update_draft,
)
from apps.route_sales.models import EmployeeShortage, ShortageStatus, ShortageType

D = Decimal
TODAY = timezone.localdate()
LAST_MONTH = TODAY.replace(day=1) - timedelta(days=1)


def journal(document, event=""):
    entry = JournalEntry.objects.get(posting_key=source_key(document, event))
    lines = {}
    for line in entry.lines.select_related("account"):
        key = (line.account.code, "Dr" if line.debit else "Cr")
        lines[key] = lines.get(key, D("0")) + (line.debit or line.credit)
    return lines


class PayrollFixtures:
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.basic = SalaryComponent.objects.get(code="BASIC")
        cls.housing = SalaryComponent.objects.create(code="HRA", name="House rent", component_type="earning")
        cls.salesman = factories.employee("EMP-S1", "Route Salesman")
        cls.clerk = factories.employee("EMP-C1", "Office Clerk")
        factories.employee("EMP-X1", "No Structure")
        for employee, basic in ((cls.salesman, "30000"), (cls.clerk, "40000")):
            SalaryStructureLine.objects.create(
                employee=employee, component=cls.basic, amount=D(basic), effective_from=date(2026, 1, 1)
            )
        SalaryStructureLine.objects.create(
            employee=cls.salesman, component=cls.housing, amount=D("5000"), effective_from=date(2026, 1, 1)
        )

    def period(self):
        return open_period(LAST_MONTH, user=self.user)

    def payroll_for(self, employee):
        return Payroll.objects.get(employee=employee, period=self.period())

    def shortage(self, amount="900"):
        """A cash shortage as a settlement would create it, with its journal."""
        from apps.inventory.models import Warehouse
        from apps.route_sales.models import SalesmanLoad, SalesmanSettlement

        main = Warehouse.objects.filter(code="MAIN").first() or factories.warehouse()
        load = SalesmanLoad.objects.create(
            load_number=f"LD-{SalesmanLoad.objects.count() + 1:06d}",
            load_date=TODAY,
            salesman=self.salesman,
            vehicle_location=factories.vehicle_location(
                f"VAN-{SalesmanLoad.objects.count()}", f"REG-{amount}"
            ),
            source_warehouse=main,
            created_by=self.user,
        )
        settlement = SalesmanSettlement.objects.create(
            settlement_number=f"STL-{load.pk:06d}",
            load=load,
            stock_checked_by=self.user,
            stock_checked_at=timezone.now(),
        )
        shortage = EmployeeShortage.objects.create(
            shortage_number=f"SH-{load.pk:06d}",
            employee=self.salesman,
            load=load,
            settlement=settlement,
            shortage_type=ShortageType.CASH,
            amount=D(amount),
        )
        post_journal(
            entry_date=TODAY,
            description="Cash shortage",
            lines=[
                debit(account_for("employee_shortages"), D(amount), party=self.salesman),
                credit(account_for("cash_over_short"), D(amount)),
            ],
            user=self.user,
        )
        return shortage


class PrepareAndApproveTests(PayrollFixtures, TestCase):
    def test_drafts_come_from_the_salary_structure(self):
        created = prepare_payrolls(self.period(), user=self.user)
        self.assertEqual({p.employee for p in created}, {self.salesman, self.clerk})
        payroll = self.payroll_for(self.salesman)
        self.assertEqual(payroll.status, PayrollStatus.DRAFT)
        self.assertEqual(payroll.total_earnings, D("35000"))
        self.assertEqual(
            sorted(payroll.items.values_list("category", flat=True)),
            [ItemCategory.ALLOWANCE, ItemCategory.BASIC],
        )
        # Preparing again adds nothing: one payroll per employee and period (FR-056).
        self.assertEqual(prepare_payrolls(self.period(), user=self.user), [])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payroll.objects.create(
                payroll_number="PAY-999999",
                employee=self.salesman,
                period=self.period(),
                prepared_by=self.user,
            )

    def test_people_who_left_are_not_paid(self):
        self.clerk.employment_status = EmploymentStatus.RESIGNED
        self.clerk.save()
        created = prepare_payrolls(self.period(), user=self.user)
        self.assertEqual([p.employee for p in created], [self.salesman])

    def test_approval_freezes_recovers_and_posts_the_accrual(self):
        shortage = self.shortage("900")
        advance = record_advance(
            employee=self.salesman,
            amount=D("5000"),
            advance_date=TODAY,
            paid_from=account_for("cash_in_hand"),
            reason="Family emergency",
            user=self.user,
        )
        self.assertEqual(journal(advance), {("1220", "Dr"): D("5000"), ("1100", "Cr"): D("5000")})
        prepare_payrolls(self.period(), user=self.user)
        payroll = self.payroll_for(self.salesman)
        update_draft(
            payroll,
            amounts={},
            new_lines=[ManualLine(ItemCategory.BONUS, "Eid bonus", D("2000"))],
            shortage_recoveries={shortage.pk: D("900")},
            advance_recoveries={advance.pk: D("2000")},
            user=self.user,
        )
        payroll.refresh_from_db()
        self.assertEqual((payroll.total_earnings, payroll.total_deductions), (D("37000"), D("2900")))
        approve_payroll(payroll, user=self.user)
        payroll.refresh_from_db()
        shortage.refresh_from_db()
        advance.refresh_from_db()
        self.assertEqual(payroll.status, PayrollStatus.APPROVED)
        self.assertEqual((shortage.recovered_amount, shortage.status), (D("900"), ShortageStatus.RECOVERED))
        self.assertEqual((advance.recovered_amount, advance.status), (D("2000"), AdvanceStatus.OPEN))
        self.assertEqual(
            journal(payroll),
            {
                ("6100", "Dr"): D("37000"),
                ("2120", "Cr"): D("34100"),
                ("1210", "Cr"): D("900"),
                ("1220", "Cr"): D("2000"),
            },
        )
        self.assertEqual(balance("payroll_payable", party=self.salesman), D("34100"))
        self.assertEqual(balance("employee_advances", party=self.salesman), D("3000"))
        with self.assertRaisesMessage(PayrollError, "approved payrolls are not changed"):
            update_draft(
                payroll,
                amounts={},
                new_lines=[],
                shortage_recoveries={},
                advance_recoveries={},
                user=self.user,
            )
        self.assertEqual([c.name for c in run_checks() if not c.ok], [])

    def test_payment_happens_once(self):
        """FR-056: duplicate payroll payment is prevented."""
        prepare_payrolls(self.period(), user=self.user)
        payroll = approve_payroll(self.payroll_for(self.clerk), user=self.user)
        bank = account_for("bank")
        with self.assertRaisesMessage(PayrollError, "approved payroll"):
            pay_payroll(self.payroll_for(self.salesman), paid_from=bank, payment_date=TODAY, user=self.user)
        pay_payroll(payroll, paid_from=bank, payment_date=TODAY, user=self.user)
        self.assertEqual(
            journal(payroll, "payment"), {("2120", "Dr"): D("40000"), ("1110", "Cr"): D("40000")}
        )
        with self.assertRaisesMessage(PayrollError, "already been paid"):
            pay_payroll(payroll, paid_from=bank, payment_date=TODAY, user=self.user)
        self.assertEqual(balance("payroll_payable", party=self.clerk), D("0"))
        self.assertEqual(JournalEntry.objects.filter(source_number=payroll.payroll_number).count(), 2)
        self.assertEqual([c.name for c in run_checks() if not c.ok], [])

    def test_payroll_is_booked_before_it_can_be_paid(self):
        """Review finding: payment can never come before the payroll is booked."""
        this_month = open_period(TODAY, user=self.user)
        prepare_payrolls(this_month, user=self.user)
        early = approve_payroll(Payroll.objects.get(employee=self.clerk, period=this_month), user=self.user)
        # Approved before the month ends: booked on the approval day.
        self.assertEqual(early.accrual_date, min(this_month.end_date, TODAY))
        self.assertEqual(
            JournalEntry.objects.get(posting_key=source_key(early)).entry_date, early.accrual_date
        )

        prepare_payrolls(self.period(), user=self.user)
        payroll = approve_payroll(self.payroll_for(self.clerk), user=self.user)
        # Approved after the month ended: booked on its last day, and not payable before that.
        self.assertEqual(payroll.accrual_date, LAST_MONTH)
        with self.assertRaisesMessage(PayrollError, "when the payroll is booked"):
            pay_payroll(
                payroll, paid_from=account_for("bank"), payment_date=self.period().start_date, user=self.user
            )
        pay_payroll(payroll, paid_from=account_for("bank"), payment_date=LAST_MONTH, user=self.user)

    def test_recovery_cannot_exceed_what_is_owed_or_make_net_pay_negative(self):
        shortage = self.shortage("900")
        prepare_payrolls(self.period(), user=self.user)
        payroll = self.payroll_for(self.salesman)
        with self.assertRaisesMessage(PayrollError, "recover between"):
            update_draft(
                payroll,
                amounts={},
                new_lines=[],
                shortage_recoveries={shortage.pk: D("901")},
                advance_recoveries={},
                user=self.user,
            )
        update_draft(
            payroll,
            amounts={},
            new_lines=[ManualLine(ItemCategory.OTHER_DEDUCTION, "Unpaid leave", D("34500"))],
            shortage_recoveries={shortage.pk: D("900")},
            advance_recoveries={},
            user=self.user,
        )
        with self.assertRaisesMessage(PayrollError, "Deductions are more than earnings"):
            approve_payroll(payroll, user=self.user)
        shortage.refresh_from_db()
        self.assertEqual(shortage.recovered_amount, D("0"))

    def test_shortage_recovered_in_one_payroll_cannot_be_recovered_again(self):
        shortage = self.shortage("900")
        prepare_payrolls(self.period(), user=self.user)
        next_period = open_period(TODAY, user=self.user)
        prepare_payrolls(next_period, user=self.user)
        first = self.payroll_for(self.salesman)
        second = Payroll.objects.get(employee=self.salesman, period=next_period)
        for payroll in (first, second):
            update_draft(
                payroll,
                amounts={},
                new_lines=[],
                shortage_recoveries={shortage.pk: D("900")},
                advance_recoveries={},
                user=self.user,
            )
        approve_payroll(first, user=self.user)
        with self.assertRaisesMessage(PayrollError, "no longer open"):
            approve_payroll(second, user=self.user)

    def test_rebuild_keeps_manual_lines_and_uses_the_new_structure(self):
        prepare_payrolls(self.period(), user=self.user)
        payroll = self.payroll_for(self.clerk)
        update_draft(
            payroll,
            amounts={},
            new_lines=[ManualLine(ItemCategory.OVERTIME, "Overtime 10 hours", D("2500"))],
            shortage_recoveries={},
            advance_recoveries={},
            user=self.user,
        )
        line = SalaryStructureLine.objects.get(employee=self.clerk)
        line.amount = D("42000")
        line.save()
        rebuild_draft(payroll, user=self.user)
        payroll.refresh_from_db()
        self.assertEqual(payroll.total_earnings, D("44500"))

    def test_zero_amount_removes_a_line(self):
        prepare_payrolls(self.period(), user=self.user)
        payroll = self.payroll_for(self.salesman)
        allowance = payroll.items.get(category=ItemCategory.ALLOWANCE)
        update_draft(
            payroll,
            amounts={allowance.pk: D("0")},
            new_lines=[],
            shortage_recoveries={},
            advance_recoveries={},
            user=self.user,
        )
        payroll.refresh_from_db()
        self.assertEqual(payroll.total_earnings, D("30000"))
