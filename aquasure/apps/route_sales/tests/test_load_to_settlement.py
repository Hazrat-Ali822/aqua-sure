"""Load to settlement (SRS workflow 6.6, AT-06, AT-13 to AT-19; Sprint 4 exit condition)."""

import uuid
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from apps.containers.models import ContainerAdjustmentReason, ContainerTransactionType
from apps.containers.services import adjust_holding, customer_holding
from apps.core.tests import factories
from apps.inventory.models import MovementType, StockBalance, StockMovement, WarehouseType
from apps.inventory.services import StockLine, post_movement
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput, customer_balance
from apps.route_sales.models import (
    DropStatus,
    EmployeeShortage,
    LoadStatus,
    SalesmanLoad,
    ShortageStatus,
    ShortageType,
)
from apps.route_sales.services import (
    DropLine,
    IssueLine,
    ReturnCount,
    RouteError,
    accept_load,
    assign_load_number,
    cancel_load,
    cancel_planned_drop,
    check_in_load,
    container_summary,
    issue_stock,
    plan_order_drop,
    post_drop,
    settle_cash,
    waive_shortage,
)
from apps.sales.models import OrderStatus, SalesOrder, SalesOrderItem
from apps.sales.services import InvoiceLine, assign_order_number, confirm_order, post_counter_sale

D = Decimal
TODAY = timezone.localdate()


def cash(amount):
    return PaymentInput(D(amount), PaymentMethod.CASH)


class RouteTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storekeeper = factories.user("store")
        cls.salesman_user = factories.user("salesman")
        cls.salesman = factories.employee("EMP-S1", "Route Salesman", user=cls.salesman_user)
        cls.main = factories.warehouse()
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.van = factories.vehicle_location()
        cls.bottle = factories.returnable_variant()
        cls.bottles = cls.bottle.container_type
        factories.price(cls.bottle, "100.00")
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("400"), unit_cost=D("40"))],
            user=cls.storekeeper,
            reason="opening",
        )
        cls.walk_in = factories.customer(
            "WALK-IN", "Walk-in customer", customer_type="Walk-in (unregistered)"
        )

    def new_load(self, salesman=None, van=None):
        load = SalesmanLoad(
            load_date=TODAY,
            salesman=salesman or self.salesman,
            vehicle_location=van or self.van,
            source_warehouse=self.main,
            created_by=self.storekeeper,
        )
        with transaction.atomic():
            assign_load_number(load)
            load.save()
        return load

    def on_route(self, quantity="200"):
        load = self.new_load()
        issue_stock(load, lines=[IssueLine(self.bottle, D(quantity))], user=self.storekeeper)
        return accept_load(load, user=self.salesman_user)

    def order(self, customer, quantity="15"):
        order = SalesOrder(customer=customer, order_date=TODAY, created_by=self.storekeeper)
        with transaction.atomic():
            assign_order_number(order)
            order.save()
        SalesOrderItem.objects.create(order=order, product_variant=self.bottle, quantity=D(quantity))
        return confirm_order(order, user=self.storekeeper)

    def stock(self, warehouse):
        balance = StockBalance.objects.filter(warehouse=warehouse, product_variant=self.bottle).first()
        return balance.quantity_on_hand if balance else D("0")

    def drop(
        self,
        load,
        *,
        planned=None,
        customer=None,
        delivered="0",
        returned="0",
        undelivered="0",
        empties=0,
        payment=None,
        order_item=None,
    ):
        return post_drop(
            load,
            planned_drop=planned,
            customer=customer,
            lines=[DropLine(self.bottle, D(delivered), D(returned), D(undelivered), order_item=order_item)],
            empties=[(self.bottles, empties)] if empties else [],
            payment=payment,
            receiver_name="Receiver",
            user=self.salesman_user,
            submission_key=uuid.uuid4(),
        )


class LoadToSettlementTests(RouteTestBase):
    def test_full_day_reconciles_stock_empties_and_cash(self):
        customers = [
            factories.customer(f"C-{n:02d}", f"Customer {n}", credit_limit=D("5000")) for n in range(1, 12)
        ]
        for customer in customers:
            adjust_holding(
                customer=customer,
                container_type=self.bottles,
                transaction_type=ContainerTransactionType.ADJUSTMENT_IN,
                quantity=10,
                reason=ContainerAdjustmentReason.OPENING,
                transaction_date=TODAY,
                user=self.storekeeper,
                submission_key=uuid.uuid4(),
            )
        # An older credit invoice that customer 1 pays on the route.
        post_counter_sale(
            customer=customers[0],
            warehouse=self.main,
            lines=[InvoiceLine(self.bottle, D("10"))],
            invoice_date=TODAY,
            user=self.storekeeper,
            payment=None,
            submission_key=uuid.uuid4(),
        )
        total_before = self.stock(self.main)

        # AT-13: issue 150 then top up 50.
        load = self.new_load()
        planned = [
            plan_order_drop(load, self.order(customer), user=self.storekeeper) for customer in customers
        ]
        issue_stock(load, lines=[IssueLine(self.bottle, D("150"))], user=self.storekeeper)
        issue_stock(load, lines=[IssueLine(self.bottle, D("50"))], user=self.storekeeper)
        self.assertEqual(self.stock(self.main), total_before - 200)
        self.assertEqual(self.stock(self.van), D("200"))
        self.assertEqual(self.stock(self.main) + self.stock(self.van), total_before)
        accept_load(load, user=self.salesman_user)

        # AT-14: 11 pre-booked drops of 15 plus one spot sale of 5 = 170 units to 12 customers.
        for index, drop in enumerate(planned):
            order_item = drop.order.items.get()
            if index == 0:
                payment = cash("2500")  # 1,500 for today plus 1,000 of the older invoice
            elif index == 1:
                payment = PaymentInput(D("1500"), PaymentMethod.BANK_TRANSFER, "TRX-1")
            else:
                payment = cash("1500")
            self.drop(load, planned=drop, delivered="15", empties=10, payment=payment, order_item=order_item)
        spot = self.drop(load, customer=self.walk_in, delivered="5", payment=cash("500"))
        self.assertIsNone(spot.order)
        self.assertEqual(spot.invoice.drop.load, load)
        self.assertEqual(self.stock(self.van), D("30"))
        self.assertEqual(load.items.get().sold_qty, D("170"))
        self.assertEqual(customer_balance(customers[0]), D("0"))
        statuses = set(SalesOrder.objects.filter(deliveries__in=planned).values_list("status", flat=True))
        self.assertEqual(statuses, {OrderStatus.DELIVERED})
        # Opening 10, plus 15 full, less 10 empties; customer 1 also took 10 at the counter earlier.
        holdings = [customer_holding(customer, self.bottles) for customer in customers]
        self.assertEqual(holdings, [25] + [15] * 10)
        self.assertEqual(customer_holding(self.walk_in, self.bottles), 5)

        # AT-18: empties collected reconcile on check-in.
        summary = container_summary(load)[self.bottles.pk]
        self.assertEqual((summary["issued"], summary["collected"]), (170, 110))

        # AT-15: 25 good + 3 damaged + 2 short = 30 left on the vehicle.
        item = load.items.get()
        settlement = check_in_load(
            load,
            counts={item.pk: ReturnCount(D("25"), D("3"), D("2"))},
            container_counts={self.bottles.pk: ReturnCount(105, 3, 2)},
            damaged_location=self.damaged,
            user=self.storekeeper,
        )
        self.assertEqual(self.stock(self.van), D("0"))
        self.assertEqual(self.stock(self.main), total_before - 200 + 25)
        self.assertEqual(self.stock(self.damaged), D("3"))
        stock_short = EmployeeShortage.objects.get(shortage_type=ShortageType.STOCK)
        self.assertEqual((stock_short.quantity, stock_short.amount), (D("2"), D("80.00")))
        self.assertEqual(stock_short.employee, self.salesman)
        container_short = EmployeeShortage.objects.get(shortage_type=ShortageType.CONTAINER)
        self.assertEqual(container_short.quantity, D("2"))
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.CHECKED_IN)

        # AT-17: expected cash 16,500 (cash only; the bank transfer is excluded); 16,000 handed over.
        settlement = settle_cash(load, cash_handed_over=D("16000"), user=self.storekeeper)
        self.assertEqual(settlement.cash_collected, D("16500.00"))
        self.assertEqual(settlement.non_cash_collected, D("1500.00"))
        self.assertEqual(settlement.cash_difference, D("-500.00"))
        cash_short = EmployeeShortage.objects.get(shortage_type=ShortageType.CASH)
        self.assertEqual((cash_short.amount, cash_short.settlement), (D("500.00"), settlement))
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.SETTLED)

        # Settled loads are locked.
        with self.assertRaises(RouteError):
            issue_stock(load, lines=[IssueLine(self.bottle, D("1"))], user=self.storekeeper)
        with self.assertRaises(RouteError):
            self.drop(load, customer=self.walk_in, delivered="1", payment=cash("100"))

        waive_shortage(cash_short, user=self.storekeeper, reason="Counted wrong at the shop")
        cash_short.refresh_from_db()
        self.assertEqual(cash_short.status, ShortageStatus.WAIVED)

    def test_counts_that_do_not_add_up_are_rejected(self):
        """AT-16."""
        load = self.on_route()
        self.drop(load, customer=self.walk_in, delivered="170", payment=cash("17000"))
        item = load.items.get()
        with self.assertRaisesMessage(RouteError, "leaves 30, but returned + damaged + short = 29"):
            check_in_load(
                load,
                counts={item.pk: ReturnCount(D("25"), D("2"), D("2"))},
                container_counts={},
                user=self.storekeeper,
            )
        self.assertFalse(StockMovement.objects.filter(movement_type=MovementType.SHORTAGE).exists())
        self.assertEqual(self.stock(self.van), D("30"))

    def test_empties_that_do_not_add_up_are_rejected(self):
        customer = factories.customer("C-1", "Customer 1")
        load = self.on_route()
        self.drop(load, customer=customer, delivered="10", payment=cash("1000"))
        self.drop(load, customer=customer, empties=6)
        item = load.items.get()
        with self.assertRaisesMessage(RouteError, "6 empties were collected"):
            check_in_load(
                load,
                counts={item.pk: ReturnCount(D("190"))},
                container_counts={self.bottles.pk: ReturnCount(5)},
                user=self.storekeeper,
            )

    def test_one_open_load_per_salesman_and_per_vehicle(self):
        """AT-19 (first part)."""
        self.on_route("10")
        second = self.new_load()
        with self.assertRaisesMessage(RouteError, "already has an open load"):
            issue_stock(second, lines=[IssueLine(self.bottle, D("1"))], user=self.storekeeper)
        other_salesman = factories.employee("EMP-S2", "Other Salesman")
        third = self.new_load(salesman=other_salesman)
        with self.assertRaisesMessage(RouteError, "already has an open load"):
            issue_stock(third, lines=[IssueLine(self.bottle, D("1"))], user=self.storekeeper)
        self.assertEqual(self.stock(self.van), D("10"))

    def test_load_with_a_planned_drop_cannot_be_checked_in(self):
        """AT-19 (second part)."""
        customer = factories.customer("C-1", "Customer 1")
        load = self.on_route("10")
        drop = plan_order_drop(load, self.order(customer, "5"), user=self.storekeeper)
        item = load.items.get()
        with self.assertRaisesMessage(RouteError, "planned delivery"):
            check_in_load(
                load, counts={item.pk: ReturnCount(D("10"))}, container_counts={}, user=self.storekeeper
            )
        cancel_planned_drop(drop, user=self.storekeeper, reason="Customer away")
        check_in_load(
            load, counts={item.pk: ReturnCount(D("10"))}, container_counts={}, user=self.storekeeper
        )
        self.assertEqual(self.stock(self.van), D("0"))

    def test_drop_quantities_reconcile_and_undelivered_stock_stays_on_the_vehicle(self):
        """AT-06 and FR-041 (split delivery)."""
        customer = factories.customer("C-1", "Customer 1", credit_limit=D("5000"))
        load = self.on_route("20")
        order = self.order(customer, "10")
        planned = plan_order_drop(load, order, user=self.storekeeper)
        drop = self.drop(
            load, planned=planned, delivered="6", returned="1", undelivered="3", order_item=order.items.get()
        )
        line = drop.items.get()
        self.assertEqual(line.dispatched_qty, line.delivered_qty + line.returned_qty + line.undelivered_qty)
        self.assertEqual(self.stock(self.van), D("14"))
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PARTIALLY_DELIVERED)
        self.assertEqual(order.items.get().outstanding_qty, D("4"))
        self.assertEqual(drop.invoice.balance_due, D("600.00"))

    def test_delivery_needs_an_issued_load_and_the_right_person(self):
        load = self.new_load()
        issue_stock(load, lines=[IssueLine(self.bottle, D("5"))], user=self.storekeeper)
        with self.assertRaisesMessage(RouteError, "has started the route"):
            post_drop(
                load,
                customer=self.walk_in,
                lines=[DropLine(self.bottle, D("1"))],
                payment=cash("100"),
                receiver_name="Receiver",
                user=self.storekeeper,
                submission_key=uuid.uuid4(),
            )
        with self.assertRaisesMessage(RouteError, "Only the load's salesman"):
            accept_load(load, user=self.storekeeper)
        accept_load(load, user=self.salesman_user)
        outsider = factories.user("outsider")
        with self.assertRaisesMessage(RouteError, "your own loads"):
            post_drop(
                load,
                customer=self.walk_in,
                lines=[DropLine(self.bottle, D("1"))],
                payment=cash("100"),
                receiver_name="Receiver",
                user=outsider,
                submission_key=uuid.uuid4(),
            )

    def test_empties_beyond_the_customers_holding_are_rejected(self):
        customer = factories.customer("C-1", "Customer 1")
        load = self.on_route("5")
        with self.assertRaisesMessage(RouteError, "holds 0"):
            self.drop(load, customer=customer, empties=2)
        self.assertFalse(load.drops.exists())

    def test_repeated_drop_submission_posts_once(self):
        load = self.on_route("5")
        key = uuid.uuid4()
        for _ in range(2):
            post_drop(
                load,
                customer=self.walk_in,
                lines=[DropLine(self.bottle, D("1"))],
                payment=cash("100"),
                receiver_name="Receiver",
                user=self.salesman_user,
                submission_key=key,
            )
        self.assertEqual(load.drops.count(), 1)
        self.assertEqual(self.stock(self.van), D("4"))

    def test_cash_only_walk_in_cannot_take_goods_on_credit_on_the_route(self):
        load = self.on_route("5")
        with self.assertRaisesMessage(RouteError, "Credit limit exceeded"):
            self.drop(load, customer=self.walk_in, delivered="2", payment=cash("100"))
        self.assertEqual(self.stock(self.van), D("5"))

    def test_draft_load_cancel_releases_planned_orders(self):
        customer = factories.customer("C-1", "Customer 1")
        load = self.new_load()
        drop = plan_order_drop(load, self.order(customer, "5"), user=self.storekeeper)
        cancel_load(load, user=self.storekeeper, reason="Vehicle broke down")
        drop.refresh_from_db()
        self.assertEqual(drop.status, DropStatus.CANCELLED)
        second = self.new_load()
        plan_order_drop(second, drop.order, user=self.storekeeper)
