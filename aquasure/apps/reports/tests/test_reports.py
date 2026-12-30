"""Reports agree with the ledger, export safe CSV, and are limited by role (SRS section 9)."""

import csv
import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.reports import profit_and_loss
from apps.accounting.services import account_for, balance
from apps.accounts.roles import AUDITOR, SALES_OFFICER, SALESMAN, STOREKEEPER
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.inventory.models import AdjustmentReason, StockBalance
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, pay_supplier, record_payment
from apps.reports.forms import SalesForm
from apps.route_sales.models import SalesmanLoad
from apps.route_sales.services import (
    DropLine,
    IssueLine,
    accept_load,
    assign_load_number,
    issue_stock,
    post_drop,
)
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, post_counter_sale, post_return

D = Decimal
TODAY = timezone.localdate()


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.auditor = make_user("auditor", AUDITOR)
        cls.user = cls.auditor
        cls.main = factories.warehouse()
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        post_adjustment(
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("300"), unit_cost=D("40"))],
            user=cls.user,
            movement_date=TODAY - timedelta(days=60),
            reason=AdjustmentReason.OPENING,
        )
        cls.shop = factories.customer(
            "SHOP", "=HYPERLINK(evil)", credit_limit=D("100000"), payment_terms_days=7
        )
        # 45 days ago, due 38 days ago: 31-60 days overdue. 2,000 of 5,000 is paid.
        cls.old_invoice = post_counter_sale(
            customer=cls.shop,
            warehouse=cls.main,
            lines=[InvoiceLine(cls.bottle, D("50"))],
            invoice_date=TODAY - timedelta(days=45),
            user=cls.user,
            payment=PaymentInput(D("2000"), PaymentMethod.CASH),
            submission_key=uuid.uuid4(),
        )
        post_return(
            cls.old_invoice,
            lines=[ReturnLine(cls.old_invoice.items.get(), D("5"), ReturnCondition.GOOD, cls.main)],
            return_date=TODAY,
            reason="Leaking",
            user=cls.user,
            submission_key=uuid.uuid4(),
        )
        record_payment(
            customer=cls.shop,
            payment=PaymentInput(D("100"), PaymentMethod.CASH),
            payment_date=TODAY,
            user=cls.user,
        )
        salesman_user = factories.user("salesman-user")
        cls.salesman = factories.employee("EMP-S1", "Route Salesman", user=salesman_user)
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=cls.salesman,
            vehicle_location=factories.vehicle_location(),
            source_warehouse=cls.main,
            created_by=cls.user,
        )
        with transaction.atomic():
            assign_load_number(load)
            load.save()
        issue_stock(load, lines=[IssueLine(cls.bottle, D("40"))], user=cls.user)
        accept_load(load, user=salesman_user)
        post_drop(
            load,
            customer=cls.shop,
            lines=[DropLine(cls.bottle, D("10"), D("0"), D("0"))],
            payment=PaymentInput(D("1000"), PaymentMethod.CASH),
            receiver_name="Guard",
            user=salesman_user,
            submission_key=uuid.uuid4(),
        )
        cls.load = load

    def csv_rows(self, name, **params):
        self.client.force_login(self.auditor)
        response = self.client.get(reverse(name), {**params, "format": "csv"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_sales_report_agrees_with_the_profit_and_loss(self):
        start = TODAY - timedelta(days=90)
        rows = self.csv_rows(
            "reports:sales", start=start.isoformat(), end=TODAY.isoformat(), group_by="product"
        )
        header, total_row = rows[0], rows[-1]
        net_sales = D(total_row[header.index("Net sales")])
        cost = D(total_row[header.index("Cost")])
        statement = profit_and_loss(start, TODAY)
        revenue = {row.account.code: row.amount for row in statement.revenue.rows}
        # Sales returns is a revenue account with a debit balance, so it is shown as -500.
        self.assertEqual(net_sales, revenue["4100"] + revenue["4110"])  # 6,000 sold - 500 returned
        self.assertEqual(net_sales, D("5500.00"))
        self.assertEqual(cost, statement.cost_of_sales.total)

    def test_receivables_ageing_buckets_and_ledger_total(self):
        rows = self.csv_rows("reports:receivables")
        header, customer = rows[0], rows[1]
        # The old invoice: 5,000 - 2,000 paid - 500 returned = 2,500, 31-60 days overdue.
        self.assertEqual(D(customer[header.index("31-60 days")]), D("2500.00"))
        # The route drop invoice (1,000, paid in full) is not open; 100 receipt is unapplied credit.
        self.assertEqual(D(customer[header.index("Credit not used")]), D("100.00"))
        self.assertEqual(D(rows[-1][header.index("Balance")]), balance("accounts_receivable"))

    def test_csv_neutralises_formulas_but_keeps_numbers(self):
        rows = self.csv_rows("reports:receivables")
        self.assertEqual(rows[1][0], "'=HYPERLINK(evil)")
        self.assertFalse(rows[1][1].startswith("'"))

    def test_payables_ageing_applies_payments_to_the_oldest_receipt(self):
        supplier = factories.supplier()
        from apps.accounting.services import credit, debit, post_journal

        for days, amount in ((100, "3000"), (10, "2000")):
            post_journal(
                entry_date=TODAY - timedelta(days=days),
                description="Goods received",
                lines=[
                    debit(account_for("raw_material_inventory"), D(amount)),
                    credit(account_for("accounts_payable"), D(amount), party=supplier),
                ],
                user=self.user,
            )
        pay_supplier(
            supplier=supplier,
            amount=D("1000"),
            payment_date=TODAY,
            paid_from=account_for("bank"),
            user=self.user,
        )
        rows = self.csv_rows("reports:payables")
        header, row = rows[0], rows[1]
        self.assertEqual(D(row[header.index("Over 90 days")]), D("2000.00"))
        self.assertEqual(D(row[header.index("0-30 days")]), D("2000.00"))
        self.assertEqual(D(rows[-1][header.index("Owed")]), balance("accounts_payable"))

    def test_route_and_vehicle_stock(self):
        rows = self.csv_rows("reports:route", start=TODAY.isoformat(), end=TODAY.isoformat())
        header, row = rows[0], rows[1]
        self.assertEqual(row[header.index("Load")], self.load.load_number)
        self.assertEqual(D(row[header.index("Loaded")]), D("40"))
        self.assertEqual(D(row[header.index("Sold")]), D("10"))
        stock = self.csv_rows("reports:vehicle_stock")
        self.assertEqual(D(stock[1][stock[0].index("Quantity")]), D("30"))
        self.assertEqual(stock[1][stock[0].index("Salesman")], "Route Salesman")

    def test_stock_movement_closing_value_equals_stock_on_hand(self):
        rows = self.csv_rows("reports:stock_movement", start=TODAY.isoformat(), end=TODAY.isoformat())
        header, row = rows[0], rows[1]
        on_hand = sum(
            (b.total_value for b in StockBalance.objects.filter(product_variant=self.bottle)), D("0")
        )
        self.assertEqual(D(row[header.index("Closing value")]), on_hand)
        self.assertEqual(D(row[header.index("Opening qty")]), D("250"))  # 300 - 50 sold before today

    def test_every_report_page_renders(self):
        self.client.force_login(self.auditor)
        index = self.client.get(reverse("reports:index"))
        for name in (
            "sales",
            "receivables",
            "payables",
            "route",
            "vehicle_stock",
            "production",
            "stock_movement",
            "expenses",
            "employee_cost",
        ):
            self.assertContains(index, reverse(f"reports:{name}"))
            self.assertEqual(self.client.get(reverse(f"reports:{name}")).status_code, 200, name)

    def test_bad_dates_show_a_message(self):
        self.client.force_login(self.auditor)
        response = self.client.get(reverse("reports:sales"), {"start": "not-a-date"})
        self.assertContains(response, "Correct the filters")

    def test_every_report_can_be_printed_or_saved_as_pdf_for_the_dates_shown(self):
        self.client.force_login(self.auditor)
        # Money to collect is "as of today", so it has a Print button but no dates.
        self.assertContains(self.client.get(reverse("reports:receivables")), "Print or save as PDF")
        for url_name in ("reports:profit_production", "accounting:trial_balance", "accounting:profit_loss"):
            self.assertContains(
                self.client.get(reverse(url_name)), "Print or save as PDF", msg_prefix=url_name
            )
        for name in ("sales", "production", "expenses", "stock_movement"):
            with self.subTest(report=name):
                response = self.client.get(
                    reverse(f"reports:{name}"), {"start": "2026-12-01", "end": "2026-12-07"}
                )
                self.assertContains(response, "data-print")
                self.assertContains(response, "Print or save as PDF")
                self.assertContains(response, 'class="print-only report-period"')
                self.assertContains(response, "2026-12-01")
                self.assertContains(response, "report-footer")

    def test_the_reports_page_shows_each_report_as_a_card_with_its_picture(self):
        self.client.force_login(self.auditor)
        page = self.client.get(reverse("reports:index"))
        self.assertContains(page, 'class="report-card"', count=len(page.context["reports"]))
        self.assertContains(page, "report-icon")
        self.assertTrue(all(report["icon"] for report in page.context["reports"]))

    def test_reports_follow_roles(self):
        officer = make_user("officer", SALES_OFFICER)
        keeper = make_user("keeper", STOREKEEPER)
        salesman = make_user("salesman", SALESMAN)
        self.client.force_login(officer)
        index = self.client.get(reverse("reports:index"))
        self.assertContains(index, reverse("reports:sales"))
        self.assertNotContains(index, reverse("reports:employee_cost"))
        self.assertEqual(self.client.get(reverse("reports:employee_cost")).status_code, 403)
        self.client.force_login(keeper)
        self.assertEqual(self.client.get(reverse("reports:sales")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reports:vehicle_stock")).status_code, 200)
        self.client.force_login(salesman)
        self.assertEqual(self.client.get(reverse("reports:index")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reports:route"), {"format": "csv"}).status_code, 403)


class EmptyReportTests(TestCase):
    def test_reports_render_with_no_data(self):
        sync_roles()
        self.client.force_login(make_user("auditor", AUDITOR))
        response = self.client.get(reverse("reports:production"), {"start": date(2026, 1, 1).isoformat()})
        self.assertContains(response, "No batches were completed")


class QuickPeriodTests(TestCase):
    def test_a_quick_period_keeps_the_other_filters_and_marks_the_one_shown(self):
        from apps.reports.views import SalesReportView

        request = RequestFactory().get("/", {"group_by": "customer", "format": "csv"})
        view = SalesReportView(request=request)
        links = view.period_links(SalesForm(request.GET))
        self.assertEqual(
            [link["label"] for link in links], ["1 day", "7 days", "30 days", "This month", "Last month"]
        )
        for link in links:
            self.assertIn("group_by=customer", link["url"])
            self.assertNotIn("format", link["url"])
        self.assertTrue(links[3]["current"] or links[0]["current"])
