"""Business documents post balanced journals that reconcile to their sub-ledgers (FR-061, AT-11)."""

import uuid
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.accounting.reconciliation import run_checks
from apps.accounting.services import account_for, balance, source_key
from apps.core.tests import factories
from apps.inventory.models import AdjustmentReason, StockMovement, WarehouseType
from apps.inventory.services import StockLine, post_adjustment, reverse_movement
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, customer_balance, pay_supplier, record_payment
from apps.production.models import Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, complete_batch, plan_batch
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.purchases.services import ReceiptLine, approve_purchase, assign_purchase_number, receive_goods
from apps.route_sales.models import EmployeeShortage, SalesmanLoad, ShortageType
from apps.route_sales.services import (
    DropLine,
    IssueLine,
    ReturnCount,
    accept_load,
    assign_load_number,
    check_in_load,
    issue_stock,
    post_drop,
    settle_cash,
    waive_shortage,
)
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, post_counter_sale, post_return

D = Decimal
TODAY = timezone.localdate()


def entry_for(document, event=""):
    return JournalEntry.objects.get(posting_key=source_key(document, event))


def lines_of(entry):
    """{(account code, side): amount} for compact assertions."""
    result = {}
    for line in entry.lines.select_related("account"):
        side = "Dr" if line.debit else "Cr"
        key = (line.account.code, side)
        result[key] = result.get(key, D("0")) + (line.debit or line.credit)
    return result


class PostingRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        cls.supplier = factories.supplier()
        cls.customer = factories.customer(credit_limit=D("10000"))

    def assert_reconciled(self):
        failures = [(c.name, c.ledger, c.source) for c in run_checks() if not c.ok]
        self.assertEqual(failures, [])

    def opening_stock(self, item, quantity, cost):
        return post_adjustment(
            warehouse=self.main,
            lines=[StockLine(item, qty_in=D(quantity), unit_cost=D(cost))],
            user=self.user,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )

    def test_opening_stock_damage_and_reversal(self):
        opening = self.opening_stock(self.bottle, "100", "40")
        self.assertEqual(lines_of(entry_for(opening)), {("1310", "Dr"): D("4000"), ("3200", "Cr"): D("4000")})
        damage = post_adjustment(
            warehouse=self.main,
            lines=[StockLine(self.bottle, qty_out=D("5"))],
            user=self.user,
            movement_date=TODAY,
            reason=AdjustmentReason.DAMAGE,
        )
        self.assertEqual(lines_of(entry_for(damage)), {("5300", "Dr"): D("200"), ("1310", "Cr"): D("200")})
        reversal = reverse_movement(damage, user=self.user, notes="Counted again")
        self.assertEqual(lines_of(entry_for(reversal)), {("1310", "Dr"): D("200"), ("5300", "Cr"): D("200")})
        self.assertEqual(balance("finished_goods_inventory"), D("4000"))
        self.assert_reconciled()

    def test_reversal_at_a_changed_average_cost_keeps_inventory_reconciled(self):
        """Review finding: +100 at 10, +100 at 20, then reverse the first. Stock leaves at the average
        of 15, so inventory falls by 1,500 and the 500 difference is an inventory loss."""
        first = self.opening_stock(self.bottle, "100", "10")
        self.opening_stock(self.bottle, "100", "20")
        reversal = reverse_movement(first, user=self.user, notes="Entered twice")
        self.assertEqual(
            lines_of(entry_for(reversal)),
            {("3200", "Dr"): D("1000"), ("1310", "Cr"): D("1500"), ("5300", "Dr"): D("500")},
        )
        self.assertEqual(balance("finished_goods_inventory"), D("1500"))
        self.assert_reconciled()

    def test_goods_receipt_creates_the_supplier_payable(self):
        purchase = PurchaseOrder(
            supplier=self.supplier, warehouse=self.main, order_date=TODAY, created_by=self.user
        )
        assign_purchase_number(purchase)
        purchase.save()
        item = PurchaseOrderItem(
            purchase=purchase, raw_material=self.cap, ordered_qty=D("1000"), unit_price=D("2.40")
        )
        item.calculate()
        item.save()
        purchase.recalculate_totals()
        purchase.save()
        approve_purchase(purchase, user=self.user)
        receipt = receive_goods(
            purchase,
            lines=[ReceiptLine(item, D("600"), D("40"))],
            warehouse=self.main,
            received_date=TODAY,
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        entry = entry_for(receipt)
        self.assertEqual(lines_of(entry), {("1300", "Dr"): D("1440"), ("2100", "Cr"): D("1440")})
        self.assertEqual(entry.lines.get(account__code="2100").supplier, self.supplier)
        self.assertEqual(balance("accounts_payable", party=self.supplier), D("1440"))
        self.assert_reconciled()
        pay_supplier(
            supplier=self.supplier,
            amount=D("1000"),
            payment_date=TODAY,
            paid_from=account_for("bank"),
            user=self.user,
        )
        self.assertEqual(balance("accounts_payable", party=self.supplier), D("440"))
        self.assert_reconciled()

    def test_production_moves_material_cost_into_finished_goods(self):
        self.opening_stock(self.cap, "1000", "2.40")
        recipe = Recipe(
            product_variant=self.bottle,
            recipe_code="STD",
            output_qty=D("100"),
            effective_from=date(2026, 1, 1),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=self.user)

        def run(accepted, rejected):
            batch = plan_batch(
                product_variant=self.bottle,
                warehouse=self.main,
                production_date=TODAY,
                planned_qty=D("200"),
                user=self.user,
            )
            return complete_batch(
                batch,
                actual_qty=D(accepted) + D(rejected),
                accepted_qty=D(accepted),
                rejected_qty=D(rejected),
                consumption={self.cap.pk: D("200")},
                checks=[],
                user=self.user,
                completion_key=uuid.uuid4(),
            )

        good = run("195", "5")
        self.assertEqual(
            lines_of(entry_for(good)),
            {
                ("1320", "Dr"): D("480"),
                ("1300", "Cr"): D("480"),
                ("1310", "Dr"): D("480"),
                ("1320", "Cr"): D("480"),
            },
        )
        failed = run("0", "200")
        self.assertEqual(lines_of(entry_for(failed))[("5200", "Dr")], D("480"))
        self.assertEqual(balance("work_in_process"), D("0"))
        self.assert_reconciled()

    def test_order_to_cash_journals(self):
        self.opening_stock(self.bottle, "100", "40")
        invoice = post_counter_sale(
            customer=self.customer,
            warehouse=self.main,
            lines=[InvoiceLine(self.bottle, D("10"))],
            invoice_date=TODAY,
            user=self.user,
            payment=PaymentInput(D("400"), PaymentMethod.CASH),
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(
            lines_of(entry_for(invoice)),
            {
                ("1200", "Dr"): D("1000"),
                ("4100", "Cr"): D("1000"),
                ("5100", "Dr"): D("400"),
                ("1310", "Cr"): D("400"),
            },
        )
        receipt = invoice.allocations.get().payment
        self.assertEqual(lines_of(entry_for(receipt)), {("1100", "Dr"): D("400"), ("1200", "Cr"): D("400")})
        bank = record_payment(
            customer=self.customer,
            payment=PaymentInput(D("100"), PaymentMethod.BANK_TRANSFER, "TRX-1"),
            payment_date=TODAY,
            user=self.user,
        )
        self.assertEqual(lines_of(entry_for(bank))[("1110", "Dr")], D("100"))

        sales_return = post_return(
            invoice,
            lines=[
                ReturnLine(invoice.items.get(), D("2"), ReturnCondition.GOOD, self.main),
                ReturnLine(invoice.items.get(), D("1"), ReturnCondition.DAMAGED, self.damaged),
            ],
            return_date=TODAY,
            reason="Leaking",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(
            lines_of(entry_for(sales_return)),
            {
                ("4110", "Dr"): D("300"),
                ("1200", "Cr"): D("300"),
                ("1310", "Dr"): D("120"),
                ("5100", "Cr"): D("120"),
            },
        )
        # 1,000 invoiced - 400 cash - 100 bank - 300 returned.
        self.assertEqual(balance("accounts_receivable", party=self.customer), D("200"))
        self.assertEqual(customer_balance(self.customer), D("200"))
        self.assert_reconciled()


class RouteJournalTests(TestCase):
    """The SRS 6.6 cash example, without the route expense (added with expenses)."""

    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.salesman = factories.employee("EMP-S1", "Route Salesman", user=cls.user)
        cls.main = factories.warehouse()
        cls.van = factories.vehicle_location()
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        cls.customer = factories.customer(credit_limit=D("50000"))
        post_adjustment(
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("300"), unit_cost=D("40"))],
            user=cls.user,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )

    def load_with_sale(self, cash="1200"):
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=self.salesman,
            vehicle_location=self.van,
            source_warehouse=self.main,
            created_by=self.user,
        )
        with transaction.atomic():
            assign_load_number(load)
            load.save()
        issue_stock(load, lines=[IssueLine(self.bottle, D("50"))], user=self.user)
        accept_load(load, user=self.user)
        post_drop(
            load,
            customer=self.customer,
            lines=[DropLine(self.bottle, D("20"), D("0"), D("0"))],
            payment=PaymentInput(D(cash), PaymentMethod.CASH),
            receiver_name="Receiver",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        return load

    def test_route_cash_stays_with_the_salesman_until_settled(self):
        load = self.load_with_sale()
        # The load issue is a transfer: no journal, total stock value unchanged.
        self.assertFalse(JournalEntry.objects.filter(source_number=load.load_number).exists())
        self.assertEqual(balance("salesman_cash", party=self.salesman), D("1200"))
        item = load.items.get()
        settlement = check_in_load(
            load, counts={item.pk: ReturnCount(D("28"), D("0"), D("2"))}, container_counts={}, user=self.user
        )
        stock_entry = entry_for(settlement, "stock")
        self.assertEqual(lines_of(stock_entry), {("1210", "Dr"): D("80"), ("1310", "Cr"): D("80")})
        self.assert_reconciled()

        settle_cash(load, cash_handed_over=D("1100"), user=self.user)
        cash_entry = entry_for(settlement, "cash")
        self.assertEqual(
            lines_of(cash_entry),
            {("1100", "Dr"): D("1100"), ("1210", "Dr"): D("100"), ("1130", "Cr"): D("1200")},
        )
        self.assertEqual(balance("salesman_cash", party=self.salesman), D("0"))
        self.assertEqual(balance("employee_shortages", party=self.salesman), D("180"))
        self.assert_reconciled()

        cash_shortage = EmployeeShortage.objects.get(shortage_type=ShortageType.CASH)
        waive_shortage(cash_shortage, user=self.user, reason="Counting error at the bank")
        self.assertEqual(
            lines_of(entry_for(cash_shortage, "waiver")), {("6200", "Dr"): D("100"), ("1210", "Cr"): D("100")}
        )
        self.assertEqual(balance("employee_shortages", party=self.salesman), D("80"))
        self.assert_reconciled()

    def test_cash_over_is_income(self):
        load = self.load_with_sale(cash="500")
        item = load.items.get()
        check_in_load(
            load, counts={item.pk: ReturnCount(D("30"), D("0"), D("0"))}, container_counts={}, user=self.user
        )
        settlement = settle_cash(load, cash_handed_over=D("520"), user=self.user)
        self.assertEqual(
            lines_of(entry_for(settlement, "cash")),
            {("1100", "Dr"): D("520"), ("1130", "Cr"): D("500"), ("6210", "Cr"): D("20")},
        )
        self.assert_reconciled()

    def test_journal_failure_rolls_back_the_document(self):
        from apps.accounting.models import Account

        Account.objects.filter(code="4100").update(active=False)
        from apps.sales.services import SalesError

        with self.assertRaisesMessage(SalesError, "inactive"):
            post_counter_sale(
                customer=self.customer,
                warehouse=self.main,
                lines=[InvoiceLine(self.bottle, D("1"))],
                invoice_date=TODAY,
                user=self.user,
                payment=None,
                submission_key=uuid.uuid4(),
            )
        self.assertFalse(StockMovement.objects.filter(movement_type="sale").exists())
        self.assert_reconciled()

    def assert_reconciled(self):
        failures = [(c.name, c.ledger, c.source) for c in run_checks() if not c.ok]
        self.assertEqual(failures, [])
