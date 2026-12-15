"""Daily forms show plain English labels (see docs/plain-wording.md)."""

import uuid
from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.core.tests import factories
from apps.inventory.models import AdjustmentReason
from apps.inventory.services import StockLine, post_adjustment
from apps.production.models import QualityParameter, Recipe, RecipeItem
from apps.production.services import approve_recipe, assign_recipe_version, plan_batch
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.purchases.services import approve_purchase, assign_purchase_number
from apps.sales.services import InvoiceLine, post_counter_sale

D = Decimal
TODAY = date(2026, 12, 5)


class PlainLabelTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sync_roles", stdout=StringIO())
        cls.user = factories.user("owner")
        cls.user.groups.add(Group.objects.get(name=roles.OWNER_ADMIN))
        cls.main = factories.warehouse()
        cls.cap = factories.material("CAP", "Cap 55 mm")

    def setUp(self):
        self.client.force_login(self.user)

    def page(self, name, *args):
        response = self.client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200)
        return response

    def assertContainsAll(self, response, *texts):
        for text in texts:
            self.assertContains(response, text)


class BuyingFormLabelTests(PlainLabelTestCase):
    def test_order_to_supplier_form(self):
        response = self.page("purchases:purchase_create")
        self.assertContainsAll(
            response, "Deliver to godown", "Expected delivery date", "Material", "Price per unit (PKR)"
        )

    def test_receive_stock_form(self):
        with transaction.atomic():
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
        response = self.page("purchases:receipt_create", purchase.pk)
        self.assertContainsAll(
            response,
            "Godown",
            "Date received",
            "Cap 55 mm: good quantity",
            "Cap 55 mm: rejected quantity",
            "Not taken into stock; stays on the order.",
        )


class ProductionFormLabelTests(PlainLabelTestCase):
    def test_plan_bottles_form(self):
        response = self.page("production:batch_create")
        self.assertContainsAll(
            response,
            "Bottles to make",
            "Material is taken from this godown, and good bottles go into it.",
        )

    def test_mark_bottles_made_form(self):
        bottle = factories.returnable_variant()
        QualityParameter.objects.create(code="PH", name="pH")
        with transaction.atomic():
            recipe = Recipe(
                product_variant=bottle,
                recipe_code="std-19l",
                output_qty=D("100"),
                effective_from=date(2026, 1, 1),
            )
            assign_recipe_version(recipe)
            recipe.save()
        RecipeItem.objects.create(recipe=recipe, raw_material=self.cap, quantity_required=D("100"))
        approve_recipe(recipe, user=self.user)
        batch = plan_batch(
            product_variant=bottle,
            warehouse=self.main,
            production_date=TODAY,
            planned_qty=D("100"),
            user=self.user,
        )
        response = self.page("production:batch_complete", batch.pk)
        self.assertContainsAll(
            response,
            "Bottles made",
            "Good bottles (go to inventory)",
            "Bad bottles (kept out of inventory)",
            "All bottles filled, good and bad.",
            "pH notes",
        )


class SellingFormLabelTests(PlainLabelTestCase):
    def assertLabels(self, response, expected):
        form = response.context["form"]
        for field, label in expected.items():
            self.assertEqual(form.fields[field].label, label, field)

    def test_new_sale_form(self):
        response = self.page("sales:invoice_create")
        self.assertContainsAll(response, "Sell from godown", "Sale date")
        self.assertLabels(response, {"warehouse": "Sell from godown", "invoice_date": "Sale date"})

    def test_money_received_allocation(self):
        bottle = factories.returnable_variant()
        factories.price(bottle, "100.00")
        post_adjustment(
            warehouse=self.main,
            lines=[StockLine(bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=self.user,
            movement_date=TODAY,
            reason=AdjustmentReason.OPENING,
        )
        customer = factories.customer("A", "Customer A", credit_limit=D("100000"))
        invoice = post_counter_sale(
            customer=customer,
            warehouse=self.main,
            lines=[InvoiceLine(bottle, D("10"))],
            invoice_date=TODAY,
            user=self.user,
            payment=None,
            submission_key=uuid.uuid4(),
        )
        response = self.client.get(reverse("payments:payment_create"), {"customer": customer.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Put towards bill {invoice.invoice_number}")
        self.assertNotContains(response, "Apply to " + invoice.invoice_number)
        self.assertContains(response, "Put towards open bills")
        self.assertContains(response, ">Put towards (PKR)</th>")
        self.assertContains(response, ">Bill</th>")
        self.assertNotContains(response, "Apply to open invoices")
        self.assertNotContains(response, "Apply (PKR)")
        self.assertNotContains(response, ">Invoice</th>")

    def test_new_expense_form(self):
        response = self.page("expenses:expense_create")
        self.assertContainsAll(
            response,
            "Type of expense",
            "What it was for",
            "Paid to",
            "How it was paid",
            "Paid from (cash or bank)",
            "Salesman load",
            "Bill or receipt number",
            "Only for expenses paid now.",
        )
        self.assertLabels(
            response,
            {
                "category": "Type of expense",
                "expense_date": "Date",
                "description": "What it was for",
                "payee": "Paid to",
                "amount": "Amount (PKR)",
                "payment_mode": "How it was paid",
                "paid_from": "Paid from (cash or bank)",
                "load": "Salesman load",
                "receipt_reference": "Bill or receipt number",
            },
        )

    def test_salesman_load_form(self):
        response = self.page("route_sales:load_create")
        self.assertContainsAll(response, "Vehicle", "From godown", "Area", "Notes")
        self.assertLabels(
            response,
            {
                "load_date": "Date",
                "vehicle_location": "Vehicle",
                "source_warehouse": "From godown",
                "route_area": "Area",
                "remarks": "Notes",
            },
        )


class PlainPageWordingTests(PlainLabelTestCase):
    """Headings, statuses and messages found in the workflow walk-through use plain words."""

    def test_new_record_pages_say_new_and_godown(self):
        response = self.page("inventory:warehouse_create")
        self.assertContains(response, "<h1>New godown</h1>", html=True)
        self.assertContainsAll(response, "Godown type", "Default godown")
        self.assertNotContains(response, "Add warehouse")
        response = self.page("purchases:purchase_create")
        self.assertContains(response, "<h1>New order to supplier</h1>", html=True)
        self.assertContains(self.page("catalog:unit_create"), "<h1>New unit</h1>", html=True)
        self.assertContains(self.page("catalog:unit_list"), ">New unit</a>")

    def test_saving_a_godown_uses_the_plain_name(self):
        response = self.client.post(
            reverse("inventory:warehouse_create"),
            {"code": "SIDE", "name": "Side godown", "warehouse_type": "main", "address": "", "active": "on"},
            follow=True,
        )
        self.assertContains(response, "Godown “Side godown (SIDE)” added.")

    def test_money_received_screens_and_messages(self):
        customer = factories.customer("C-9", "Corner Shop")
        response = self.page("payments:payment_create")
        self.assertContains(response, "<h1>Money received</h1>", html=True)
        self.assertNotContains(response, "Record payment")
        response = self.client.get(reverse("payments:payment_create") + f"?customer={customer.pk}")
        self.assertContains(response, "Save money received")
        response = self.client.post(
            reverse("payments:payment_create") + f"?customer={customer.pk}",
            {
                "payment_date": TODAY.isoformat(),
                "amount": "500",
                "method": "cash",
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
            },
            follow=True,
        )
        self.assertContains(response, "Money received and saved (RCT-")
        self.assertNotContains(response, "recorded.")

    def test_supplier_payment_and_receipt_statuses(self):
        from apps.accounting.models import Account

        supplier = factories.supplier("S-9", "Packaging House")
        bank = Account.objects.filter(is_cash=True).order_by("code").first()
        response = self.page("payments:supplier_payment_create")
        self.assertContains(response, "Save payment")
        self.assertNotContains(response, "Record payment")
        response = self.client.post(
            reverse("payments:supplier_payment_create"),
            {
                "supplier": supplier.pk,
                "payment_date": TODAY.isoformat(),
                "amount": "1000",
                "paid_from": bank.pk,
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
            },
            follow=True,
        )
        self.assertContains(response, "Payment to supplier saved (SP-")
        self.assertContains(response, '<span class="status status-ok">Paid</span>', html=True)
        self.assertNotContains(response, ">Posted<")
