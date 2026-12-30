"""Payroll screens: HR prepares, the owner approves, the accountant pays (SRS workflow 6.4)."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.services import account_for
from apps.accounts.roles import ACCOUNTANT, AUDITOR, HR_PAYROLL, OWNER_ADMIN, SALESMAN
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.payroll.models import (
    ItemCategory,
    Payroll,
    PayrollPeriod,
    PayrollStatus,
    SalaryAdvance,
    SalaryComponent,
)

D = Decimal
TODAY = timezone.localdate()


class PayrollViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.hr = make_user("hr", HR_PAYROLL)
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.auditor = make_user("auditor", AUDITOR)
        cls.salesman = make_user("salesman", SALESMAN)
        cls.employee = factories.employee("EMP-1", "Office Clerk")

    def test_full_cycle_on_screen(self):
        self.client.force_login(self.hr)
        self.client.post(
            reverse("payroll:structure_create"),
            {
                "employee": self.employee.pk,
                "component": SalaryComponent.objects.get(code="BASIC").pk,
                "amount": "40000",
                "effective_from": date(2026, 1, 1).isoformat(),
                "effective_to": "",
            },
        )
        response = self.client.post(reverse("payroll:period_create"), {"month": TODAY.strftime("%Y-%m")})
        period = PayrollPeriod.objects.get()
        self.assertRedirects(response, reverse("payroll:period_detail", args=[period.pk]))
        self.assertContains(
            self.client.get(reverse("payroll:period_detail", args=[period.pk])), "Press Prepare payrolls"
        )
        self.client.post(reverse("payroll:period_prepare", args=[period.pk]))
        payroll = Payroll.objects.get()
        draft_page = self.client.get(reverse("payroll:payroll_detail", args=[payroll.pk]))
        self.assertEqual([s.state for s in draft_page.context["flow_steps"]], ["done", "now", "later"])
        self.assertEqual(payroll.net_pay, D("40000"))

        basic = payroll.items.get(category=ItemCategory.BASIC)
        response = self.client.post(
            reverse("payroll:payroll_edit", args=[payroll.pk]),
            {
                f"line_{basic.pk}": "40000",
                "new_category_1": ItemCategory.BONUS,
                "new_description_1": "Eid bonus",
                "new_amount_1": "3000",
            },
        )
        self.assertRedirects(response, reverse("payroll:payroll_detail", args=[payroll.pk]))
        payroll.refresh_from_db()
        self.assertEqual(payroll.net_pay, D("43000"))
        self.assertEqual(
            self.client.post(reverse("payroll:payroll_approve", args=[payroll.pk])).status_code, 403
        )

        self.client.force_login(self.owner)
        self.client.post(reverse("payroll:payroll_approve", args=[payroll.pk]))
        payroll.refresh_from_db()
        self.assertEqual(payroll.status, PayrollStatus.APPROVED)

        self.client.force_login(self.accountant)
        self.assertEqual(self.client.get(reverse("payroll:payroll_edit", args=[payroll.pk])).status_code, 403)
        page = self.client.get(reverse("payroll:payroll_detail", args=[payroll.pk]))
        self.assertContains(page, 'id="pay-salary"')
        self.assertContains(page, "Fill in the Pay form below")
        self.client.post(
            reverse("payroll:payroll_pay", args=[payroll.pk]),
            {"paid_from": account_for("bank").pk, "payment_date": TODAY.isoformat()},
        )
        payroll.refresh_from_db()
        self.assertEqual(payroll.status, PayrollStatus.PAID)
        paid_page = self.client.get(reverse("payroll:payroll_detail", args=[payroll.pk]))
        self.assertEqual([s.state for s in paid_page.context["flow_steps"]], ["done", "done", "done"])
        self.assertContains(paid_page, "Done. This salary is paid.")
        # A second click returns to the payroll instead of paying again.
        again = self.client.post(
            reverse("payroll:payroll_pay", args=[payroll.pk]),
            {"paid_from": account_for("bank").pk, "payment_date": TODAY.isoformat()},
        )
        self.assertRedirects(again, reverse("payroll:payroll_detail", args=[payroll.pk]))

    def test_accountant_pays_advances(self):
        self.client.force_login(self.accountant)
        self.client.post(
            reverse("payroll:advance_create"),
            {
                "employee": self.employee.pk,
                "advance_date": TODAY.isoformat(),
                "amount": "5000",
                "paid_from": account_for("cash_in_hand").pk,
                "reason": "Medical",
                "submission_key": "6f1c2d3e-4b5a-4c6d-8e9f-0a1b2c3d4e5f",
            },
        )
        advance = SalaryAdvance.objects.get()
        self.assertEqual(advance.amount, D("5000"))
        self.client.force_login(self.hr)
        self.assertEqual(
            self.client.get(reverse("payroll:advance_detail", args=[advance.pk])).status_code, 200
        )
        self.assertEqual(self.client.get(reverse("payroll:advance_create")).status_code, 403)

    def test_salary_data_is_hidden_from_route_staff(self):
        for name in ("payroll:period_list", "payroll:structure_list", "payroll:advance_list"):
            self.client.force_login(self.salesman)
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
            self.client.force_login(self.auditor)
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
