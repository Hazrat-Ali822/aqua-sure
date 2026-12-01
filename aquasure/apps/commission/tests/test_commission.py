"""Commission (AT-08): source, rule, basis, rate and amount are kept; returns reverse it."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.accounting.reconciliation import run_checks
from apps.accounting.services import source_key
from apps.commission.models import (
    CalculationStatus,
    CommissionAssignment,
    CommissionBasis,
    CommissionLine,
    CommissionPlan,
    CommissionRule,
    RuleType,
)
from apps.commission.services import CommissionError, approve_calculation, calculate
from apps.core.tests import factories
from apps.inventory.models import AdjustmentReason, WarehouseType
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, record_payment
from apps.payroll.models import ItemCategory, Payroll, SalaryComponent, SalaryStructureLine
from apps.payroll.services import approve_payroll, open_period, prepare_payrolls, rebuild_draft
from apps.sales.models import ReturnCondition, SalesChannel
from apps.sales.services import InvoiceLine, ReturnLine, post_invoice, post_return

D = Decimal
TODAY = timezone.localdate()


class CommissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.salesman = factories.employee("EMP-S1", "Route Salesman")
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged", warehouse_type=WarehouseType.DAMAGED)
        cls.bottle = factories.returnable_variant()
        cls.small = factories.variant("AS-1.5L", D("1.5"))
        factories.price(cls.bottle, "100.00")
        factories.price(cls.small, "50.00")
        post_adjustment(
            warehouse=cls.main,
            lines=[
                StockLine(cls.bottle, qty_in=D("500"), unit_cost=D("40")),
                StockLine(cls.small, qty_in=D("500"), unit_cost=D("20")),
            ],
            user=cls.user,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        cls.customer = factories.customer(credit_limit=D("100000"))
        cls.period = open_period(TODAY, user=cls.user)

    def plan(self, basis=CommissionBasis.INVOICE_VALUE, *rules):
        plan = CommissionPlan.objects.create(
            code=f"P-{CommissionPlan.objects.count() + 1}", name="Plan", basis=basis
        )
        for rule in rules:
            CommissionRule.objects.create(plan=plan, **rule)
        CommissionAssignment.objects.create(
            employee=self.salesman, plan=plan, effective_from=date(2026, 1, 1)
        )
        return plan

    def sell(self, *lines):
        return post_invoice(
            customer=self.customer,
            warehouse=self.main,
            lines=[InvoiceLine(variant, D(qty)) for variant, qty in lines],
            invoice_date=TODAY,
            user=self.user,
            channel=SalesChannel.SALESMAN,
            salesman=self.salesman,
        )

    def test_each_line_keeps_source_rule_basis_rate_and_amount(self):
        self.plan(
            CommissionBasis.INVOICE_VALUE,
            {"rule_type": RuleType.PERCENTAGE, "rate": D("2")},
            {"rule_type": RuleType.PER_UNIT, "rate": D("5"), "product_variant": self.bottle, "priority": 100},
        )
        invoice = self.sell((self.bottle, "10"), (self.small, "20"))
        calculation = calculate(self.salesman, self.period, user=self.user)
        lines = {
            line.invoice_item.product_variant: line
            for line in calculation.lines.select_related("invoice_item")
        }
        bottle, small = lines[self.bottle], lines[self.small]
        # The product rule wins at equal priority: PKR 5 x 10 bottles.
        self.assertEqual((bottle.basis_amount, bottle.rate, bottle.amount), (D("1000"), D("5"), D("50")))
        self.assertIn("per unit", bottle.rule_text)
        # The general rule: 2% of PKR 1,000.
        self.assertEqual((small.basis_amount, small.rate, small.amount), (D("1000"), D("2"), D("20")))
        self.assertEqual(calculation.amount, D("70"))
        self.assertIn(invoice.invoice_number, small.description)

    def test_tiers_and_target_bonus_use_the_period_total(self):
        self.plan(
            CommissionBasis.INVOICE_VALUE,
            {"rule_type": RuleType.PERCENTAGE, "rate": D("1"), "max_basis": D("4999.99")},
            {"rule_type": RuleType.PERCENTAGE, "rate": D("3"), "min_basis": D("5000")},
            {"rule_type": RuleType.TARGET_BONUS, "rate": D("1000"), "min_basis": D("5000")},
        )
        self.sell((self.bottle, "30"))
        self.sell((self.bottle, "30"))
        calculation = calculate(self.salesman, self.period, user=self.user)
        # PKR 6,000 total: 3% on every line plus the bonus.
        self.assertEqual(calculation.amount, D("180") + D("1000"))

    def test_return_reverses_at_the_original_rate_and_sources_count_once(self):
        """FR-054 and AT-08."""
        self.plan(CommissionBasis.INVOICE_VALUE, {"rule_type": RuleType.PERCENTAGE, "rate": D("2")})
        invoice = self.sell((self.bottle, "10"))
        first = calculate(self.salesman, self.period, user=self.user)
        approve_calculation(first, user=self.user)
        self.assertEqual(first.amount, D("20"))
        post_return(
            invoice,
            lines=[ReturnLine(invoice.items.get(), D("4"), ReturnCondition.DAMAGED, self.damaged)],
            return_date=TODAY,
            reason="Leaking",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        next_period = open_period(TODAY.replace(day=1) + timedelta(days=32), user=self.user)
        second = calculate(self.salesman, next_period, user=self.user)
        self.assertEqual(second.amount, D("-8"))  # 4 of 10 returned: 40% of PKR 20
        reversal = second.lines.get()
        self.assertIsNotNone(reversal.return_item)
        self.assertTrue(reversal.rule_text.startswith("Reversal"))
        self.assertEqual(CommissionLine.objects.filter(invoice_item__invoice=invoice).count(), 1)

    def test_approved_calculation_is_frozen(self):
        self.plan(CommissionBasis.INVOICE_VALUE, {"rule_type": RuleType.PERCENTAGE, "rate": D("2")})
        self.sell((self.bottle, "10"))
        calculation = approve_calculation(
            calculate(self.salesman, self.period, user=self.user), user=self.user
        )
        self.assertEqual(calculation.status, CalculationStatus.APPROVED)
        with self.assertRaisesMessage(CommissionError, "approved"):
            calculate(self.salesman, self.period, user=self.user)

    def test_collections_basis(self):
        self.plan(CommissionBasis.COLLECTED_AMOUNT, {"rule_type": RuleType.PERCENTAGE, "rate": D("1")})
        self.sell((self.bottle, "10"))
        record_payment(
            customer=self.customer,
            payment=PaymentInput(D("700"), PaymentMethod.CASH),
            payment_date=TODAY,
            user=self.user,
            collected_by=self.salesman,
        )
        calculation = calculate(self.salesman, self.period, user=self.user)
        self.assertEqual(calculation.amount, D("7"))
        self.assertIsNotNone(calculation.lines.get().payment)

    def test_payroll_pays_approved_commission_once(self):
        SalaryStructureLine.objects.create(
            employee=self.salesman,
            component=SalaryComponent.objects.get(code="BASIC"),
            amount=D("30000"),
            effective_from=date(2026, 1, 1),
        )
        self.plan(CommissionBasis.INVOICE_VALUE, {"rule_type": RuleType.PERCENTAGE, "rate": D("2")})
        self.sell((self.bottle, "10"))
        calculation = calculate(self.salesman, self.period, user=self.user)
        prepare_payrolls(self.period, user=self.user)
        payroll = Payroll.objects.get(employee=self.salesman)
        # A draft commission is not paid.
        self.assertFalse(payroll.items.filter(category=ItemCategory.COMMISSION).exists())
        approve_calculation(calculation, user=self.user)
        rebuild_draft(payroll, user=self.user)
        item = payroll.items.get(category=ItemCategory.COMMISSION)
        self.assertEqual(item.amount, D("20"))
        approve_payroll(payroll, user=self.user)
        entry = JournalEntry.objects.get(posting_key=source_key(payroll))
        self.assertEqual(entry.lines.get(account__code="6110").debit, D("20"))
        calculation.refresh_from_db()
        self.assertEqual(calculation.payroll_item, item)
        next_period = open_period(TODAY.replace(day=1) + timedelta(days=32), user=self.user)
        prepare_payrolls(next_period, user=self.user)
        later = Payroll.objects.get(employee=self.salesman, period=next_period)
        self.assertFalse(later.items.filter(category=ItemCategory.COMMISSION).exists())
        self.assertEqual([c.name for c in run_checks() if not c.ok], [])

    def test_commission_only_salesman_gets_a_payroll(self):
        self.plan(CommissionBasis.INVOICE_VALUE, {"rule_type": RuleType.PERCENTAGE, "rate": D("2")})
        self.sell((self.bottle, "10"))
        approve_calculation(calculate(self.salesman, self.period, user=self.user), user=self.user)
        created = prepare_payrolls(self.period, user=self.user)
        self.assertEqual([payroll.employee for payroll in created], [self.salesman])
        self.assertEqual(created[0].net_pay, D("20"))

    def test_return_after_a_plan_change_reverses_under_the_original_plan(self):
        """Review finding: the return follows its sale's plan, basis and rate, not the plan in force
        on the return date."""
        value_plan = CommissionPlan.objects.create(
            code="VALUE", name="Value", basis=CommissionBasis.INVOICE_VALUE
        )
        CommissionRule.objects.create(plan=value_plan, rule_type=RuleType.PERCENTAGE, rate=D("5"))
        units_plan = CommissionPlan.objects.create(
            code="UNITS", name="Units", basis=CommissionBasis.PRODUCT_QUANTITY
        )
        CommissionRule.objects.create(plan=units_plan, rule_type=RuleType.PER_UNIT, rate=D("3"))
        CommissionAssignment.objects.create(
            employee=self.salesman,
            plan=value_plan,
            effective_from=date(2026, 1, 1),
            effective_to=TODAY - timedelta(days=1),
        )
        CommissionAssignment.objects.create(employee=self.salesman, plan=units_plan, effective_from=TODAY)
        invoice = post_invoice(
            customer=self.customer,
            warehouse=self.main,
            lines=[InvoiceLine(self.bottle, D("10"))],
            invoice_date=TODAY - timedelta(days=1),
            user=self.user,
            channel=SalesChannel.SALESMAN,
            salesman=self.salesman,
        )
        first = approve_calculation(calculate(self.salesman, self.period, user=self.user), user=self.user)
        self.assertEqual(first.amount, D("50"))
        post_return(
            invoice,
            lines=[ReturnLine(invoice.items.get(), D("4"), ReturnCondition.DAMAGED, self.damaged)],
            return_date=TODAY,
            reason="Leaking",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        next_period = open_period(TODAY.replace(day=1) + timedelta(days=32), user=self.user)
        second = calculate(self.salesman, next_period, user=self.user)
        reversal = second.lines.get()
        self.assertEqual(
            (reversal.plan, reversal.basis_amount, reversal.amount), (value_plan, D("-400"), D("-20"))
        )
        self.assertEqual(second.amount, D("-20"))

    def test_sale_and_return_in_the_same_period_net_out(self):
        self.plan(CommissionBasis.PRODUCT_QUANTITY, {"rule_type": RuleType.PER_UNIT, "rate": D("3")})
        invoice = self.sell((self.bottle, "10"))
        post_return(
            invoice,
            lines=[ReturnLine(invoice.items.get(), D("10"), ReturnCondition.DAMAGED, self.damaged)],
            return_date=TODAY,
            reason="Wrong order",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        calculation = calculate(self.salesman, self.period, user=self.user)
        self.assertEqual(calculation.amount, D("0"))
        self.assertEqual(calculation.lines.count(), 2)
