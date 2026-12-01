"""Commission screens: setup by HR, approval by the owner, salesmen see their own only."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import HR_PAYROLL, OWNER_ADMIN, SALESMAN
from apps.commission.models import (
    CalculationStatus,
    CommissionAssignment,
    CommissionCalculation,
    CommissionPlan,
)
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payroll.services import open_period
from apps.sales.models import SalesChannel
from apps.sales.services import InvoiceLine, post_invoice

D = Decimal
TODAY = timezone.localdate()


class CommissionViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.hr = make_user("hr", HR_PAYROLL)
        cls.salesman_user = make_user("salesman", SALESMAN)
        cls.other_user = make_user("other", SALESMAN)
        cls.salesman = factories.employee("EMP-S1", "Route Salesman", user=cls.salesman_user)
        cls.other = factories.employee("EMP-S2", "Other Salesman", user=cls.other_user)
        main = factories.warehouse()
        bottle = factories.variant()
        factories.price(bottle, "100.00")
        post_adjustment(
            warehouse=main,
            lines=[StockLine(bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=cls.owner,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        customer = factories.customer(credit_limit=D("100000"))
        for employee in (cls.salesman, cls.other):
            post_invoice(
                customer=customer,
                warehouse=main,
                lines=[InvoiceLine(bottle, D("10"))],
                invoice_date=TODAY,
                user=cls.owner,
                channel=SalesChannel.SALESMAN,
                salesman=employee,
            )
        cls.period = open_period(TODAY, user=cls.owner)

    def test_setup_calculate_and_approve(self):
        self.client.force_login(self.hr)
        response = self.client.post(
            reverse("commission:plan_create"),
            {
                "code": "ROUTE",
                "name": "Route sales",
                "basis": "invoice_value",
                "description": "",
                "active": "on",
                **formset_data(
                    [
                        {
                            "product_variant": "",
                            "rule_type": "percentage",
                            "rate": "2",
                            "min_basis": "0",
                            "max_basis": "",
                            "priority": "100",
                            "active": "on",
                        }
                    ]
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        plan = CommissionPlan.objects.get()
        self.assertEqual(plan.rules.count(), 1)
        for employee in (self.salesman, self.other):
            self.client.post(
                reverse("commission:assignment_create"),
                {
                    "employee": employee.pk,
                    "plan": plan.pk,
                    "effective_from": date(2026, 1, 1).isoformat(),
                    "effective_to": "",
                },
            )
        self.assertEqual(CommissionAssignment.objects.count(), 2)
        self.client.post(reverse("commission:calculation_create"), {"period": self.period.pk})
        calculation = CommissionCalculation.objects.get(employee=self.salesman)
        self.assertEqual(calculation.amount, D("20"))
        detail = self.client.get(reverse("commission:calculation_detail", args=[calculation.pk]))
        self.assertContains(detail, "Percentage of the basis 2<")
        self.assertEqual(
            self.client.post(reverse("commission:calculation_approve", args=[calculation.pk])).status_code,
            403,
        )
        self.client.force_login(self.owner)
        self.client.post(reverse("commission:calculation_approve", args=[calculation.pk]))
        calculation.refresh_from_db()
        self.assertEqual(calculation.status, CalculationStatus.APPROVED)

        # A salesman sees their own commission and not a colleague's.
        self.client.force_login(self.salesman_user)
        listing = self.client.get(reverse("commission:calculation_list"))
        self.assertContains(listing, calculation.calculation_number)
        other_calc = CommissionCalculation.objects.get(employee=self.other)
        self.assertNotContains(listing, other_calc.calculation_number)
        self.assertEqual(
            self.client.get(reverse("commission:calculation_detail", args=[other_calc.pk])).status_code, 404
        )
        self.assertEqual(self.client.get(reverse("commission:plan_list")).status_code, 403)
