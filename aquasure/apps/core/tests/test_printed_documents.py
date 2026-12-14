"""Printable sheets for documents that go to a supplier or a customer."""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.accounting.services import account_for, credit, debit, post_journal
from apps.accounts import roles
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import MovementType
from apps.inventory.services import StockLine, post_movement
from apps.payments.models import CustomerPayment
from apps.payments.services import pay_supplier
from apps.purchases.models import PurchaseOrder, PurchaseStatus
from apps.sales.models import SalesInvoice, SalesReturn

D = Decimal
TODAY = timezone.localdate()


class PrintedDocumentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.buyer = make_user("buyer", roles.PURCHASING_OFFICER)
        cls.salesman = make_user("salesman", roles.SALESMAN)
        cls.main = factories.warehouse(is_default=True)
        cls.cap = factories.material()
        cls.supplier = factories.supplier(name="Chenab Packaging")
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=cls.owner,
        )
        cls.shop = factories.customer("SHOP-1", "Corner Shop", credit_limit=D("5000"))

    # ---- helpers -------------------------------------------------------------------------------

    def make_order(self, discount="0"):
        data = {
            "supplier": str(self.supplier.pk),
            "warehouse": str(self.main.pk),
            "order_date": "2026-11-01",
            "expected_date": "",
            "notes": "Deliver before noon",
            **formset_data(
                [
                    {
                        "raw_material": str(self.cap.pk),
                        "ordered_qty": "1000",
                        "unit_price": "2.50",
                        "discount": discount,
                        "tax": "0",
                    }
                ]
            ),
        }
        self.client.force_login(self.buyer)
        self.client.post(reverse("purchases:purchase_create"), data)
        return PurchaseOrder.objects.get()

    def make_sale_with_return(self):
        self.client.force_login(self.owner)
        self.client.post(
            reverse("sales:invoice_create"),
            {
                "customer": self.shop.pk,
                "warehouse": self.main.pk,
                "invoice_date": TODAY.isoformat(),
                "amount_received": "400",
                "method": "cash",
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
                f"empties_{self.bottle.container_type_id}": "0",
                **formset_data([{"product_variant": self.bottle.pk, "quantity": "10"}]),
            },
        )
        invoice = SalesInvoice.objects.get()
        item = invoice.items.get()
        self.client.post(
            reverse("sales:return_create", args=[invoice.pk]),
            {
                "return_date": TODAY.isoformat(),
                "reason": "Leaking",
                "good_location": self.main.pk,
                "damaged_location": "",
                "submission_key": str(uuid.uuid4()),
                f"good_{item.pk}": "2",
                f"damaged_{item.pk}": "",
            },
        )
        return invoice, SalesReturn.objects.get()

    # ---- order to supplier ---------------------------------------------------------------------

    def test_order_to_supplier_prints_only_once_approved(self):
        order = self.make_order()
        detail = reverse("purchases:purchase_detail", args=[order.pk])
        print_url = reverse("purchases:purchase_print", args=[order.pk])
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(detail), print_url)
        self.assertEqual(self.client.get(print_url).status_code, 404)

        self.client.post(reverse("purchases:purchase_approve", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseStatus.APPROVED)
        self.assertContains(self.client.get(detail), f'href="{print_url}"')
        self.assertContains(self.client.get(detail), "Print order")

    def test_order_sheet_has_what_the_supplier_needs_and_nothing_internal(self):
        order = self.make_order()
        self.client.force_login(self.owner)
        self.client.post(reverse("purchases:purchase_approve", args=[order.pk]))
        response = self.client.get(reverse("purchases:purchase_print", args=[order.pk]))
        self.assertEqual(response.status_code, 200)
        for text in (
            "Order to supplier",
            order.purchase_number,
            "Chenab Packaging",
            "Main warehouse",
            "1,000",
            "2.50",
            "PKR 2,500.00",
            "Deliver before noon",
            "Approved by",
            "data-print",
        ):
            self.assertContains(response, text)
        for text in ("Rejected", "Outstanding", "Created by", "Journal"):
            self.assertNotContains(response, text)
        # Columns for a discount or tax appear only when an order has one.
        self.assertNotContains(response, "Discount (PKR)")

    def test_order_sheet_shows_a_discount_when_there_is_one(self):
        order = self.make_order(discount="100")
        self.client.force_login(self.owner)
        self.client.post(reverse("purchases:purchase_approve", args=[order.pk]))
        response = self.client.get(reverse("purchases:purchase_print", args=[order.pk]))
        self.assertContains(response, "Discount (PKR)")
        self.assertContains(response, "PKR 2,400.00")

    def test_order_sheet_needs_permission_to_see_orders(self):
        order = self.make_order()
        self.client.force_login(self.owner)
        self.client.post(reverse("purchases:purchase_approve", args=[order.pk]))
        print_url = reverse("purchases:purchase_print", args=[order.pk])
        self.client.logout()
        self.assertEqual(self.client.get(print_url).status_code, 302)
        self.client.force_login(self.salesman)
        self.assertEqual(self.client.get(print_url).status_code, 403)

    # ---- receipt and credit note ---------------------------------------------------------------

    def test_receipt_shows_the_money_and_what_it_paid(self):
        invoice, _ = self.make_sale_with_return()
        payment = CustomerPayment.objects.get()
        detail = reverse("payments:payment_detail", args=[payment.pk])
        print_url = reverse("payments:payment_print", args=[payment.pk])
        self.assertContains(self.client.get(detail), f'href="{print_url}"')
        response = self.client.get(print_url)
        for text in ("Receipt", payment.payment_number, "Corner Shop", "PKR 400.00", invoice.invoice_number):
            self.assertContains(response, text)
        self.assertNotContains(response, "Journal")

    def test_credit_note_shows_the_goods_and_the_credit(self):
        invoice, sales_return = self.make_sale_with_return()
        detail = reverse("sales:return_detail", args=[sales_return.pk])
        print_url = reverse("sales:return_print", args=[sales_return.pk])
        self.assertContains(self.client.get(detail), f'href="{print_url}"')
        response = self.client.get(print_url)
        for text in (
            "Credit note",
            sales_return.return_number,
            "Corner Shop",
            invoice.invoice_number,
            "Leaking",
            "PKR 200.00",
        ):
            self.assertContains(response, text)
        self.assertNotContains(response, "Returned to")

    def test_customer_sheets_need_permission(self):
        _, sales_return = self.make_sale_with_return()
        payment = CustomerPayment.objects.get()
        urls = [
            reverse("payments:payment_print", args=[payment.pk]),
            reverse("sales:return_print", args=[sales_return.pk]),
        ]
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(make_user("nobody"))
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

    # ---- payment slip --------------------------------------------------------------------------

    def test_payment_slip_shows_the_amount_and_what_is_still_owed(self):
        post_journal(
            entry_date=TODAY,
            description="Goods received",
            lines=[
                debit(account_for("raw_material_inventory"), D("5000")),
                credit(account_for("accounts_payable"), D("5000"), party=self.supplier),
            ],
            user=self.owner,
        )
        payment = pay_supplier(
            supplier=self.supplier,
            amount=D("3000"),
            payment_date=TODAY,
            paid_from=account_for("bank"),
            reference="CHQ-77",
            user=self.owner,
        )
        self.assertTrue(JournalEntry.objects.exists())
        self.client.force_login(self.owner)
        detail = reverse("payments:supplier_payment_detail", args=[payment.pk])
        print_url = reverse("payments:supplier_payment_print", args=[payment.pk])
        self.assertContains(self.client.get(detail), f'href="{print_url}"')
        response = self.client.get(print_url)
        for text in (payment.payment_number, "Chenab Packaging", "CHQ-77", "PKR 3,000.00", "PKR 2,000.00"):
            self.assertContains(response, text)

    # ---- the bill keeps working with the shared page head --------------------------------------

    def test_bill_still_shows_the_business_head(self):
        invoice, _ = self.make_sale_with_return()
        response = self.client.get(reverse("sales:invoice_print", args=[invoice.pk]))
        self.assertContains(response, "Pure Water. Pure Confidence.")
        self.assertContains(response, "Still to pay")
