"""List screens and reports run a fixed number of queries, however many rows they show
(Sprint 6 performance testing: no per-row queries)."""

import uuid
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Unit, UnitType
from apps.core.tests import factories
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.payments.models import PaymentMethod
from apps.payments.services import PaymentInput
from apps.production.models import Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, complete_batch, plan_batch
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.purchases.services import ReceiptLine, approve_purchase, assign_purchase_number, receive_goods
from apps.sales.services import InvoiceLine, post_counter_sale

D = Decimal
TODAY = timezone.localdate()
PAGES = (
    ("dashboard:home", {}),
    ("inventory:bottle_stock_list", {}),
    ("inventory:material_stock_list", {}),
    ("inventory:movement_list", {}),
    ("sales:invoice_list", {}),
    ("payments:payment_list", {}),
    ("payments:account_list", {}),
    ("accounting:journal_list", {}),
    ("accounting:trial_balance", {}),
    ("reports:sales", {"group_by": "product"}),
    ("reports:sales", {"group_by": "customer"}),
    ("reports:receivables", {}),
    ("reports:stock_movement", {}),
    ("production:batch_create", {}),
    ("reports:profit_production", {}),
)


class QueryCountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="a-long-test-password-1")
        cls.main = factories.warehouse(is_default=True)
        cls.added = 0

    def add_sales(self, count: int) -> None:
        """Each round adds a new product size (with its own unit), a new customer and a sale."""
        for _ in range(count):
            n = self.added = self.added + 1
            unit = Unit.objects.create(
                symbol=f"U{n}", name=f"Unit {n}", unit_type=UnitType.VOLUME, decimal_places=3
            )
            variant = factories.variant(f"SKU-{n}", D(n))
            variant.capacity_unit = unit
            variant.save(update_fields=["capacity_unit"])
            factories.price(variant, "50.00")
            post_adjustment(
                warehouse=self.main,
                lines=[StockLine(variant, qty_in=D("20"), unit_cost=D("10"))],
                user=self.admin,
                movement_date=TODAY,
                reason=AdjustmentReason.OPENING,
            )
            post_counter_sale(
                customer=factories.customer(f"C-{n}", f"Customer {n}", credit_limit=D("100000")),
                warehouse=self.main,
                lines=[InvoiceLine(variant, D("2"))],
                invoice_date=TODAY,
                user=self.admin,
                payment=PaymentInput(D("40"), PaymentMethod.CASH),
                submission_key=uuid.uuid4(),
            )

    def add_production(self, count: int) -> None:
        """Each round adds a new raw material (received, in stock), a recipe and a completed batch
        that used more of the material than planned."""
        supplier = getattr(self, "supplier", None) or factories.supplier()
        self.supplier = supplier
        for _ in range(count):
            n = self.produced = getattr(self, "produced", 0) + 1
            material = factories.material(f"RM-{n}", f"Material {n}")
            variant = factories.variant(f"PV-{n}", D(100 + n))
            purchase = PurchaseOrder(
                supplier=supplier, warehouse=self.main, order_date=TODAY, created_by=self.admin
            )
            assign_purchase_number(purchase)
            purchase.save()
            line = PurchaseOrderItem(
                purchase=purchase, raw_material=material, ordered_qty=D("500"), unit_price=D("2.50")
            )
            line.calculate()
            line.save()
            purchase.recalculate_totals()
            purchase.save()
            approve_purchase(purchase, user=self.admin)
            receive_goods(
                purchase,
                lines=[ReceiptLine(line, D("490"), D("10"))],
                warehouse=self.main,
                received_date=TODAY,
                user=self.admin,
                submission_key=uuid.uuid4(),
            )
            recipe = Recipe(
                product_variant=variant,
                recipe_code=f"std-{n}",
                output_qty=D("100"),
                effective_from=TODAY.replace(year=2020),
            )
            assign_recipe_version(recipe)
            recipe.save()
            RecipeItem.objects.create(recipe=recipe, raw_material=material, quantity_required=D("100"))
            approve_recipe(recipe, user=self.admin)
            batch = plan_batch(
                product_variant=variant,
                warehouse=self.main,
                production_date=TODAY,
                planned_qty=D("100"),
                user=self.admin,
            )
            complete_batch(
                batch,
                actual_qty=D("100"),
                accepted_qty=D("98"),
                rejected_qty=D("2"),
                consumption={material.pk: D("110")},
                checks=[],
                user=self.admin,
                completion_key=uuid.uuid4(),
            )

    def counts(self) -> dict:
        self.client.force_login(self.admin)
        result = {}
        for name, params in PAGES:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse(name), params)
            self.assertEqual(response.status_code, 200, name)
            result[(name, tuple(params.items()))] = len(queries)
        return result

    def test_queries_do_not_grow_with_rows(self):
        self.add_sales(2)
        self.add_production(2)
        few = self.counts()
        self.add_sales(5)
        self.add_production(5)
        many = self.counts()
        for page, count in few.items():
            with self.subTest(page=page):
                self.assertEqual(many[page], count)
