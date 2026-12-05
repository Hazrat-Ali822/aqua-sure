"""Dashboard metrics: figures read back from records created through the real posting services."""

import uuid
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone

from apps.accounting.models import Account
from apps.core.tests import factories
from apps.dashboard import metrics
from apps.dashboard.metrics import MadeLine, MaterialUseLine, QuantityLine, StockLine
from apps.expenses.models import Expense, ExpenseCategory, ExpenseStatus
from apps.inventory.models import MovementType, WarehouseType
from apps.inventory.services import StockLine as PostedStockLine
from apps.inventory.services import post_movement
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, record_payment
from apps.production.models import Recipe, RecipeItem
from apps.production.services import (
    approve_recipe,
    assign_recipe_version,
    complete_batch,
    plan_batch,
)
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.purchases.services import ReceiptLine, approve_purchase, assign_purchase_number, receive_goods
from apps.route_sales.models import (
    EmployeeShortage,
    SalesmanLoad,
    SalesmanSettlement,
    ShortageStatus,
    ShortageType,
)
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, post_counter_sale, post_return

D = Decimal
TODAY = date(2026, 12, 5)
LAST_MONTH = date(2026, 11, 20)
MONTH = (date(2026, 12, 1), TODAY)


class MetricsBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.bottle = factories.returnable_variant()
        cls.small = factories.variant("AS-1500", D("1.5"))
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=D("100000"))
        factories.price(cls.bottle, "100.00")
        factories.price(cls.small, "50.00")

    def open_stock(self, *lines, warehouse=None):
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=warehouse or self.main,
            lines=[PostedStockLine(item, qty_in=D(qty), unit_cost=D("10")) for item, qty in lines],
            user=self.user,
            reason="opening",
        )

    def sell(self, lines, invoice_date=TODAY):
        return post_counter_sale(
            customer=self.shop,
            warehouse=self.main,
            lines=[InvoiceLine(variant, D(qty)) for variant, qty in lines],
            invoice_date=invoice_date,
            user=self.user,
            payment=None,
            submission_key=uuid.uuid4(),
        )

    def make_recipe(self):
        recipe = Recipe(
            product_variant=self.bottle,
            recipe_code="std-19l",
            output_qty=D("100"),
            effective_from=date(2026, 1, 1),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        return approve_recipe(recipe, user=self.user)

    def plan(self, qty, production_date=TODAY):
        return plan_batch(
            product_variant=self.bottle,
            warehouse=self.main,
            production_date=production_date,
            planned_qty=D(qty),
            user=self.user,
        )

    def complete(self, batch, actual, accepted, rejected, cap):
        return complete_batch(
            batch,
            actual_qty=D(actual),
            accepted_qty=D(accepted),
            rejected_qty=D(rejected),
            consumption={self.cap.pk: D(cap)},
            checks=[],
            user=self.user,
            completion_key=uuid.uuid4(),
        )


class PeriodTests(TestCase):
    def test_period_ranges(self):
        self.assertEqual(
            metrics.period_ranges(TODAY),
            {"today": (TODAY, TODAY), "month": (date(2026, 12, 1), TODAY)},
        )

    def test_everything_empty(self):
        start, end = MONTH
        self.assertEqual(metrics.stock_received(start, end), (0, []))
        self.assertEqual(metrics.bottles_made(start, end), [])
        self.assertEqual(metrics.material_used(start, end), [])
        self.assertEqual(metrics.sales(start, end), (D("0"), []))
        self.assertEqual(metrics.money_received(start, end), D("0"))
        self.assertEqual(metrics.stock_in_godown(), [])
        self.assertEqual(metrics.needs_attention(factories.user("nobody")), [])


class StockReceivedTests(MetricsBase):
    def test_stock_received_counts_accepted_quantity_per_material(self):
        purchase = PurchaseOrder(
            supplier=factories.supplier(), warehouse=self.main, order_date=TODAY, created_by=self.user
        )
        assign_purchase_number(purchase)
        purchase.save()
        line = PurchaseOrderItem(
            purchase=purchase, raw_material=self.cap, ordered_qty=D("1000"), unit_price=D("2.50")
        )
        line.calculate()
        line.save()
        purchase.recalculate_totals()
        purchase.save()
        approve_purchase(purchase, user=self.user)
        receive_goods(
            purchase,
            lines=[ReceiptLine(line, D("990"), D("10"))],
            warehouse=self.main,
            received_date=TODAY,
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(metrics.stock_received(*MONTH), (1, [QuantityLine("Cap 55 mm", "pc", D("990"))]))
        self.assertEqual(metrics.stock_received(date(2026, 11, 1), date(2026, 11, 30)), (0, []))


class ProductionMetricsTests(MetricsBase):
    def setUp(self):
        self.open_stock((self.cap, "1000"))
        self.make_recipe()

    def test_bottles_made_only_counts_completed_batches(self):
        self.complete(self.plan("100"), actual="95", accepted="92", rejected="3", cap="100")
        self.plan("50")
        lines = metrics.bottles_made(*MONTH)
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(line.name, str(self.bottle))
        self.assertEqual(line.unit, "units")
        self.assertEqual((line.planned, line.made, line.rejected, line.shortfall), (100, 95, 3, 5))
        self.assertIsInstance(line, MadeLine)

    def test_material_used_flags_overuse(self):
        self.complete(self.plan("100"), actual="100", accepted="100", rejected="0", cap="104")
        lines = metrics.material_used(*MONTH)
        self.assertEqual(lines, [MaterialUseLine("Cap 55 mm", "pc", D("100"), D("104"))])
        self.assertTrue(lines[0].overused)

    def test_material_used_within_plan_is_not_flagged(self):
        self.complete(self.plan("100"), actual="100", accepted="100", rejected="0", cap="100")
        self.assertFalse(metrics.material_used(*MONTH)[0].overused)

    def test_batches_outside_the_range_are_ignored(self):
        self.complete(self.plan("100", LAST_MONTH), actual="100", accepted="100", rejected="0", cap="100")
        self.assertEqual(metrics.bottles_made(*MONTH), [])
        self.assertEqual(metrics.material_used(*MONTH), [])


class SalesMetricsTests(MetricsBase):
    def setUp(self):
        self.open_stock((self.bottle, "500"), (self.small, "500"))

    def test_sales_nets_returns_and_can_be_negative(self):
        invoice = self.sell([(self.bottle, "5")], invoice_date=LAST_MONTH)
        post_return(
            invoice,
            lines=[ReturnLine(invoice.items.get(), D("2"), ReturnCondition.GOOD, self.main)],
            return_date=TODAY,
            reason="Leaking seal",
            user=self.user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(metrics.sales(date(2026, 11, 1), date(2026, 11, 30))[0], D("500.00"))
        amount, lines = metrics.sales(*MONTH)
        self.assertEqual(amount, D("-200.00"))
        self.assertEqual(lines, [QuantityLine(str(self.bottle), "units", D("-2"))])

    def test_sales_keeps_variants_separate(self):
        self.sell([(self.bottle, "10"), (self.small, "3")])
        amount, lines = metrics.sales(*MONTH)
        self.assertEqual(amount, D("1150.00"))
        self.assertEqual(
            sorted((line.name, line.quantity) for line in lines),
            sorted([(str(self.bottle), D("10")), (str(self.small), D("3"))]),
        )
        self.assertEqual([line.name for line in lines], sorted(line.name for line in lines))

    def test_money_received_sums_payments_in_range(self):
        for amount, day in (("300", TODAY), ("200", TODAY), ("999", LAST_MONTH)):
            record_payment(
                customer=self.shop,
                payment=PaymentInput(D(amount), PaymentMethod.CASH),
                payment_date=day,
                user=self.user,
            )
        self.assertEqual(metrics.money_received(*MONTH), D("500"))


class StockInGodownTests(MetricsBase):
    def test_stock_in_godown_ignores_vehicle_stock_and_flags_minimum(self):
        self.bottle.min_stock = D("50")
        self.bottle.save()
        self.open_stock((self.bottle, "20"), (self.cap, "500"))
        van = factories.vehicle_location()
        self.open_stock((self.bottle, "80"), warehouse=van)
        self.assertEqual(van.warehouse_type, WarehouseType.VEHICLE)
        self.assertEqual(
            metrics.stock_in_godown(),
            [
                StockLine(str(self.bottle), "units", D("20"), True),
                StockLine("Cap 55 mm", "pc", D("500"), False),
            ],
        )

    def test_zero_quantity_rows_are_hidden_unless_below_a_minimum(self):
        extra = factories.material("LBL", "Label")
        short = factories.material("SEAL", "Seal", minimum=D("10"))
        self.open_stock((self.bottle, "5"), (self.small, "5"), (self.cap, "5"), (extra, "5"), (short, "5"))
        # Sell/consume down to zero through real movements.
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=self.main,
            lines=[
                PostedStockLine(item, qty_out=D("5"))
                for item in (self.bottle, self.small, self.cap, extra, short)
            ],
            user=self.user,
            reason="count",
        )
        self.bottle.min_stock = D("20")
        self.bottle.save()
        names = [line.name for line in metrics.stock_in_godown()]
        self.assertEqual(sorted(names), sorted([str(self.bottle), "Seal"]))


class NeedsAttentionTests(MetricsBase):
    def test_needs_attention_hides_zero_and_unpermitted(self):
        PurchaseOrder.objects.create(
            purchase_number="PO-1",
            supplier=factories.supplier(),
            warehouse=self.main,
            order_date=TODAY,
            created_by=self.user,
        )
        plain = factories.user("plain")
        self.assertEqual(metrics.needs_attention(plain), [])
        allowed = factories.user("allowed")
        allowed.user_permissions.add(Permission.objects.get(codename="view_purchaseorder"))
        self.assertEqual(
            metrics.needs_attention(allowed),
            [("Orders to suppliers waiting for approval", 1, "purchases:purchase_list")],
        )


class DraftAndShortageAttentionTests(MetricsBase):
    def grant(self, codename):
        person = factories.user(f"viewer-{codename}")
        person.user_permissions.add(Permission.objects.get(codename=codename))
        return person

    def test_draft_expenses_are_counted_for_those_who_can_see_expenses(self):
        category = ExpenseCategory.objects.create(
            code="FUEL", name="Fuel", expense_account=Account.objects.get(code="6300")
        )
        for number, status in (("EXP-1", ExpenseStatus.DRAFT), ("EXP-2", ExpenseStatus.APPROVED)):
            approval = (
                {"approved_by": self.user, "approved_at": timezone.now()} if status == "approved" else {}
            )
            Expense.objects.create(
                expense_number=number,
                category=category,
                expense_date=TODAY,
                description="Diesel",
                amount=D("100"),
                paid_from=Account.objects.get(code="1100"),
                status=status,
                **approval,
                created_by=self.user,
            )
        self.assertEqual(
            metrics.needs_attention(self.grant("view_expense")),
            [("Expenses waiting for approval", 1, "expenses:expense_list")],
        )
        self.assertEqual(metrics.needs_attention(factories.user("nobody")), [])

    def test_open_shortages_are_counted_for_those_who_can_see_shortages(self):
        salesman = factories.employee()
        load = SalesmanLoad.objects.create(
            load_number="LD-000001",
            load_date=TODAY,
            salesman=salesman,
            vehicle_location=factories.vehicle_location(),
            source_warehouse=self.main,
            created_by=self.user,
        )
        settlement = SalesmanSettlement.objects.create(
            settlement_number="STL-000001",
            load=load,
            stock_checked_by=self.user,
            stock_checked_at=timezone.now(),
        )
        for number, status in (("SH-1", ShortageStatus.OPEN), ("SH-2", ShortageStatus.RECOVERED)):
            EmployeeShortage.objects.create(
                shortage_number=number,
                employee=salesman,
                load=load,
                settlement=settlement,
                shortage_type=ShortageType.CASH,
                amount=D("900"),
                status=status,
            )
        self.assertEqual(
            metrics.needs_attention(self.grant("view_employeeshortage")),
            [("Salesman shortages not cleared", 1, "route_sales:shortage_list")],
        )
        self.assertEqual(metrics.needs_attention(factories.user("nobody")), [])


class OverusedBatchAttentionTests(MetricsBase):
    def test_this_months_overused_batches_are_counted(self):
        self.open_stock((self.cap, "1000"))
        self.make_recipe()
        self.complete(self.plan("100"), actual="100", accepted="100", rejected="0", cap="104")
        self.complete(self.plan("100", LAST_MONTH), actual="100", accepted="100", rejected="0", cap="104")
        owner = factories.user("owner")
        owner.user_permissions.add(Permission.objects.get(codename="view_productionbatch"))
        self.assertEqual(
            metrics.needs_attention(owner, today=TODAY),
            [("Batches that used more material than planned", 1, "production:batch_list")],
        )


class QueryCountTests(MetricsBase):
    def test_functions_use_a_fixed_number_of_queries(self):
        self.open_stock((self.bottle, "100"), (self.small, "100"), (self.cap, "100"))
        self.sell([(self.bottle, "1"), (self.small, "2")])
        with self.assertNumQueries(3):
            metrics.sales(*MONTH)
        with self.assertNumQueries(3):
            metrics.stock_in_godown()
