"""The whole stock chain in one run: buy material, make bottles, sell them, take some back.

Each step is tested on its own elsewhere; this checks that the steps hand over to each other
correctly and that the stock, inventory and money figures agree at the end.
"""

import uuid
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounting.reconciliation import run_checks
from apps.core.tests import factories
from apps.inventory.models import StockBalance, WarehouseType
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, customer_balance
from apps.production.models import Recipe, RecipeItem
from apps.production.services import (
    approve_recipe,
    assign_recipe_version,
    complete_batch,
    plan_batch,
)
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.purchases.services import (
    ReceiptLine,
    approve_purchase,
    assign_purchase_number,
    receive_goods,
)
from apps.reports.queries import total_receivable
from apps.route_sales.models import EmployeeShortage, SalesmanLoad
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
)
from apps.sales.models import ReturnCondition
from apps.sales.services import InvoiceLine, ReturnLine, post_counter_sale, post_return

D = Decimal
TODAY = timezone.localdate()


class StockChainTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = factories.user()
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.cap = factories.material("CAP", "Cap 55 mm")
        cls.supplier = factories.supplier()
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=D("50000"))

    def on_hand(self, item, warehouse=None):
        field = "raw_material" if item == self.cap else "product_variant"
        row = StockBalance.objects.filter(warehouse=warehouse or self.main, **{field: item}).first()
        return row.quantity_on_hand if row else D("0")

    def buy(self, accepted, rejected="0"):
        purchase = PurchaseOrder(
            supplier=self.supplier, warehouse=self.main, order_date=date(2026, 11, 1), created_by=self.user
        )
        assign_purchase_number(purchase)
        purchase.save()
        line = PurchaseOrderItem(
            purchase=purchase, raw_material=self.cap, ordered_qty=D("1000"), unit_price=D("2.00")
        )
        line.calculate()
        line.save()
        purchase.recalculate_totals()
        purchase.save()
        approve_purchase(purchase, user=self.user)
        receive_goods(
            purchase,
            lines=[ReceiptLine(line, D(accepted), D(rejected))],
            warehouse=self.main,
            received_date=TODAY,
            user=self.user,
            submission_key=uuid.uuid4(),
        )

    def make_bottles(self, qty, caps_used):
        recipe = Recipe(
            product_variant=self.bottle,
            recipe_code="std",
            output_qty=D("100"),
            effective_from=date(2026, 1, 1),
        )
        assign_recipe_version(recipe)
        recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=self.user)
        batch = plan_batch(
            product_variant=self.bottle,
            warehouse=self.main,
            production_date=TODAY,
            planned_qty=D(qty),
            user=self.user,
        )
        complete_batch(
            batch,
            actual_qty=D(qty),
            accepted_qty=D(qty),
            rejected_qty=D("0"),
            consumption={self.cap.pk: D(caps_used)},
            checks=[],
            user=self.user,
            completion_key=uuid.uuid4(),
        )

    def test_buy_make_sell_and_return_move_the_right_stock(self):
        # 1. Buying: only the accepted quantity goes into material stock.
        self.buy(accepted="900", rejected="100")
        self.assertEqual(self.on_hand(self.cap), D("900"))
        self.assertEqual(self.on_hand(self.bottle), D("0"))

        # 2. Making 200 bottles: material goes down, made bottles go up.
        self.make_bottles("200", caps_used="200")
        self.assertEqual(self.on_hand(self.cap), D("700"))
        self.assertEqual(self.on_hand(self.bottle), D("200"))

        # 3. Selling 50 on credit: bottles go down, the customer owes the money.
        invoice = post_counter_sale(
            customer=self.shop,
            warehouse=self.main,
            lines=[InvoiceLine(self.bottle, D("50"))],
            invoice_date=TODAY,
            user=self.user,
            payment=None,
            empties=(),
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(self.on_hand(self.bottle), D("150"))
        self.assertEqual(self.on_hand(self.cap), D("700"))  # selling never touches material
        self.assertEqual(customer_balance(self.shop), D("5000.00"))

        # 4. Returns: 10 good go back to the godown, 5 damaged go to damaged stock.
        item = invoice.items.get()
        for qty, condition, warehouse in (
            ("10", ReturnCondition.GOOD, self.main),
            ("5", ReturnCondition.DAMAGED, self.damaged),
        ):
            post_return(
                invoice,
                lines=[ReturnLine(item, D(qty), condition, warehouse)],
                return_date=TODAY,
                reason="Customer sent back",
                user=self.user,
                submission_key=uuid.uuid4(),
            )
        self.assertEqual(self.on_hand(self.bottle), D("160"))
        self.assertEqual(self.on_hand(self.bottle, self.damaged), D("5"))

        # 5. Money: 15 bottles credited at 100 each, and every screen's figure agrees.
        invoice.refresh_from_db()
        self.assertEqual(invoice.balance_due, D("3500.00"))
        self.assertEqual(customer_balance(self.shop), D("3500.00"))
        self.assertEqual(total_receivable(), D("3500.00"))
        self.assert_ledger_matches_stock_and_money()

    def assert_ledger_matches_stock_and_money(self):
        for check in run_checks():
            self.assertTrue(check.ok, f"{check.name}: ledger {check.ledger} vs {check.source}")

    def test_cash_sale_and_a_van_day_keep_stock_cash_and_ledger_in_step(self):
        self.buy(accepted="1000")
        self.make_bottles("300", caps_used="300")
        walk_in = factories.customer("WALK-IN", "Cash customer")

        # Cash sale at the counter: bottles go down, paid in full, nothing owed.
        post_counter_sale(
            customer=walk_in,
            warehouse=self.main,
            lines=[InvoiceLine(self.bottle, D("20"))],
            invoice_date=TODAY,
            user=self.user,
            payment=PaymentInput(D("2000"), PaymentMethod.CASH),
            empties=(),
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(self.on_hand(self.bottle), D("280"))
        self.assertEqual(customer_balance(walk_in), D("0"))

        # Van: 100 bottles leave the godown and sit on the van.
        salesman_user = factories.user("salesman")
        salesman = factories.employee("EMP-S1", "Route Salesman", user=salesman_user)
        van = factories.vehicle_location()
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=salesman,
            vehicle_location=van,
            source_warehouse=self.main,
            created_by=self.user,
        )
        assign_load_number(load)
        load.save()
        issue_stock(load, lines=[IssueLine(self.bottle, D("100"))], user=self.user)
        accept_load(load, user=salesman_user)
        self.assertEqual(self.on_hand(self.bottle), D("180"))
        self.assertEqual(self.on_hand(self.bottle, van), D("100"))

        # Sold from the van for cash: 40 bottles, 4000.
        post_drop(
            load,
            planned_drop=None,
            customer=walk_in,
            lines=[DropLine(self.bottle, D("40"), D("0"), D("0"))],
            empties=[],
            payment=PaymentInput(D("4000"), PaymentMethod.CASH),
            receiver_name="Receiver",
            user=salesman_user,
            submission_key=uuid.uuid4(),
        )
        self.assertEqual(self.on_hand(self.bottle, van), D("60"))

        # Check-in: 60 left = 55 good back to the godown, 3 damaged, 2 missing.
        item = load.items.get()
        check_in_load(
            load,
            counts={item.pk: ReturnCount(D("55"), D("3"), D("2"))},
            container_counts={},
            damaged_location=self.damaged,
            user=self.user,
        )
        self.assertEqual(self.on_hand(self.bottle, van), D("0"))
        self.assertEqual(self.on_hand(self.bottle), D("235"))
        self.assertEqual(self.on_hand(self.bottle, self.damaged), D("3"))
        missing = EmployeeShortage.objects.get()
        self.assertEqual((missing.quantity, missing.amount), (D("2"), D("4.00")))

        # Cash: the salesman hands over all 4000 collected, so nothing is short.
        settlement = settle_cash(load, cash_handed_over=D("4000"), user=self.user)
        self.assertEqual(settlement.cash_collected, D("4000.00"))
        self.assertEqual(settlement.cash_difference, D("0.00"))
        self.assertEqual(EmployeeShortage.objects.count(), 1)  # only the missing bottles

        self.assert_ledger_matches_stock_and_money()
