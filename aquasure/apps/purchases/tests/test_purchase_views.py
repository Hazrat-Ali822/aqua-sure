"""Purchase screens over HTTP: create, approve, receive, permissions and locking."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.services import account_for
from apps.accounts import roles
from apps.audit.models import AuditEvent
from apps.core.tests import factories
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.inventory.models import StockBalance
from apps.purchases.models import PurchaseOrder, PurchaseReceipt, PurchaseStatus

D = Decimal


class PurchaseScreenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.main = factories.warehouse(is_default=True)
        cls.cap = factories.material()
        cls.supplier = factories.supplier()
        cls.buyer = make_user("buyer", roles.PURCHASING_OFFICER)
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.store = make_user("store", roles.STOREKEEPER)

    def create_order(self, rows=None):
        rows = rows or [
            {
                "raw_material": str(self.cap.pk),
                "ordered_qty": "1000",
                "unit_price": "2.50",
                "discount": "0",
                "tax": "0",
            }
        ]
        data = {
            "supplier": str(self.supplier.pk),
            "warehouse": str(self.main.pk),
            "order_date": "2026-11-01",
            "expected_date": "",
            "notes": "",
        }
        data.update(formset_data(rows))
        self.client.force_login(self.buyer)
        return self.client.post(reverse("purchases:purchase_create"), data)

    def approve(self, purchase):
        self.client.force_login(self.owner)
        return self.client.post(reverse("purchases:purchase_approve", args=[purchase.pk]))

    def test_buyer_creates_order_with_server_side_totals(self):
        response = self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.assertRedirects(response, reverse("purchases:purchase_detail", args=[purchase.pk]))
        self.assertEqual(purchase.purchase_number, "PO-000001")
        self.assertEqual(purchase.total, D("2500.00"))
        self.assertEqual(purchase.created_by, self.buyer)

    def test_order_needs_items_and_unique_materials(self):
        self.assertEqual(self.create_order(rows=[{}]).status_code, 400)
        duplicate = {
            "raw_material": str(self.cap.pk),
            "ordered_qty": "1",
            "unit_price": "1",
            "discount": "0",
            "tax": "0",
        }
        response = self.create_order(rows=[duplicate, duplicate])
        self.assertContains(response, "only once", status_code=400)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_discount_cannot_exceed_line_amount(self):
        response = self.create_order(
            rows=[
                {
                    "raw_material": str(self.cap.pk),
                    "ordered_qty": "10",
                    "unit_price": "1",
                    "discount": "11",
                    "tax": "0",
                }
            ]
        )
        self.assertContains(response, "cannot exceed the line amount", status_code=400)

    def test_buyer_cannot_approve_but_owner_can(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.assertEqual(
            self.client.post(reverse("purchases:purchase_approve", args=[purchase.pk])).status_code, 403
        )
        self.approve(purchase)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.APPROVED)
        self.assertEqual(purchase.approved_by, self.owner)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.RECORD_APPROVED).exists())

    def test_approved_order_is_locked_for_editing(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("purchases:purchase_update", args=[purchase.pk]))
        self.assertRedirects(response, reverse("purchases:purchase_detail", args=[purchase.pk]))
        response = self.client.post(
            reverse("purchases:purchase_update", args=[purchase.pk]), {"supplier": "x"}
        )
        self.assertRedirects(response, reverse("purchases:purchase_detail", args=[purchase.pk]))

    def test_actions_require_post(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get(reverse("purchases:purchase_approve", args=[purchase.pk])).status_code, 405
        )

    def test_storekeeper_receives_goods_into_stock(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        item = purchase.items.get()
        self.client.force_login(self.store)
        form = self.client.get(reverse("purchases:receipt_create", args=[purchase.pk])).context["form"]
        key = form["submission_key"].value()
        data = {
            "warehouse": str(self.main.pk),
            "received_date": timezone.localdate().isoformat(),
            "notes": "DN-77",
            "submission_key": str(key),
            f"accepted_{item.pk}": "400",
            f"rejected_{item.pk}": "10",
        }
        response = self.client.post(reverse("purchases:receipt_create", args=[purchase.pk]), data)
        receipt = PurchaseReceipt.objects.get()
        self.assertRedirects(response, reverse("purchases:receipt_detail", args=[receipt.pk]))
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("400"))
        # The same form submitted again does not post a second receipt.
        self.client.post(reverse("purchases:receipt_create", args=[purchase.pk]), data)
        self.assertEqual(PurchaseReceipt.objects.count(), 1)
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("400"))
        self.assertContains(self.client.get(reverse("purchases:receipt_detail", args=[receipt.pk])), "DN-77")

    def test_receipt_pages_use_plain_words(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        item = purchase.items.get()
        self.client.force_login(self.store)
        page = self.client.get(reverse("purchases:receipt_create", args=[purchase.pk]))
        self.assertContains(
            page,
            "The quantity ordered is already filled in. If everything came, just press Receive stock.",
        )
        self.assertContains(page, "Receive stock</button>")
        self.assertNotContains(page, "Post goods receipt")
        self.assertNotContains(page, "Only accepted quantities")
        key = page.context["form"]["submission_key"].value()
        response = self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": str(key),
                f"accepted_{item.pk}": "400",
                f"rejected_{item.pk}": "10",
            },
            follow=True,
        )
        receipt = PurchaseReceipt.objects.get()
        self.assertContains(response, f"Stock received and added to the godown ({receipt.receipt_number}).")
        self.assertNotContains(response, "posted.")
        self.assertContains(
            response,
            'class="account-link topbar-back" href="'
            + reverse("purchases:purchase_history")
            + '">&larr; History</a>',
        )
        # Unit cost is shown with 2 decimals.
        self.assertNotContains(response, ".0000")
        # The receipt page uses the same words as the receive form.
        self.assertContains(response, "Godown")
        for header in ("Good", "Rejected", "Cost each", "Value of good quantity"):
            self.assertContains(response, f'<th scope="col" class="num">{header}</th>')
        self.assertContains(response, "PKR 2.50")
        for old in (">Warehouse<", ">Accepted<", ">Unit cost<", "Accepted value"):
            self.assertNotContains(response, old)
        self.assertContains(response, "Cost each is rounded to 2 decimals; the value uses the exact cost.")
        self.assertContains(response, '<span class="status status-ok">Received</span>', html=True)

    def test_over_receipt_shows_error(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        item = purchase.items.get()
        self.client.force_login(self.store)
        data = {
            "warehouse": str(self.main.pk),
            "received_date": timezone.localdate().isoformat(),
            "submission_key": "6f1c2b8e-1d2a-4f5b-9c3d-123456789abc",
            f"accepted_{item.pk}": "1001",
        }
        response = self.client.post(reverse("purchases:receipt_create", args=[purchase.pk]), data)
        self.assertContains(response, "still on order", status_code=400)
        self.assertFalse(PurchaseReceipt.objects.exists())

    def test_receive_screen_is_filled_in_and_refuses_rejected_on_top_of_everything(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        item = purchase.items.get()
        self.client.force_login(self.store)
        url = reverse("purchases:receipt_create", args=[purchase.pk])
        form = self.client.get(url).context["form"]
        self.assertEqual(form[f"accepted_{item.pk}"].value(), "1000")
        self.assertIsNone(form[f"rejected_{item.pk}"].value())
        data = {
            "warehouse": str(self.main.pk),
            "received_date": timezone.localdate().isoformat(),
            "submission_key": form["submission_key"].value(),
            f"accepted_{item.pk}": "1000",
            f"rejected_{item.pk}": "10",
        }
        response = self.client.post(url, data)
        self.assertContains(response, "Lower the good quantity", status_code=400)
        self.assertFalse(PurchaseReceipt.objects.exists())

    def test_order_list_offers_receive_only_once_an_order_can_be_received(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        receive = reverse("purchases:receipt_create", args=[purchase.pk])
        self.client.force_login(self.store)
        self.assertNotContains(self.client.get(reverse("purchases:purchase_list")), receive)
        self.approve(purchase)
        self.client.force_login(self.store)
        self.assertContains(self.client.get(reverse("purchases:purchase_list")), f'href="{receive}">Receive<')

    def test_a_fully_received_order_moves_from_the_order_list_to_history(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        orders, history = reverse("purchases:purchase_list"), reverse("purchases:purchase_history")
        opens = reverse("purchases:purchase_detail", args=[purchase.pk])
        self.assertContains(self.client.get(orders), opens)
        self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a11",
                f"accepted_{purchase.items.get().pk}": "1000",
            },
        )
        self.assertNotContains(self.client.get(orders), opens)
        page = self.client.get(history)
        self.assertContains(page, opens)
        self.assertEqual(page.context["rows"][0]["object"].arrived_on, timezone.localdate())

    def test_a_part_received_order_can_be_closed_with_a_reason(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        close = reverse("purchases:purchase_close", args=[purchase.pk])
        detail = reverse("purchases:purchase_detail", args=[purchase.pk])
        # Nothing has arrived yet: that order is cancelled, not closed.
        self.client.force_login(self.buyer)
        self.assertNotContains(self.client.get(detail), close)
        self.client.post(close, {"reason": "No stock"})
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.APPROVED)

        self.client.force_login(self.store)
        self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a12",
                f"accepted_{purchase.items.get().pk}": "900",
            },
        )
        # Receiving is not enough to close an order.
        self.assertEqual(self.client.post(close, {"reason": "No stock"}).status_code, 403)

        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(detail), close)
        self.client.post(close, {"reason": "  "})
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.PARTIALLY_RECEIVED)

        response = self.client.post(close, {"reason": "Supplier has no more"}, follow=True)
        purchase.refresh_from_db()
        self.assertEqual((purchase.status, purchase.closed_by), (PurchaseStatus.CLOSED, self.buyer))
        self.assertContains(response, "Supplier has no more")
        self.assertNotContains(self.client.get(reverse("purchases:purchase_list")), detail)
        self.assertContains(self.client.get(reverse("purchases:purchase_history")), detail)
        # What arrived stays in stock, and no more can be received.
        self.assertEqual(StockBalance.objects.get(raw_material=self.cap).quantity_on_hand, D("900"))
        self.client.force_login(self.store)
        self.assertRedirects(self.client.get(reverse("purchases:receipt_create", args=[purchase.pk])), detail)

    def test_future_receipt_date_is_rejected(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        item = purchase.items.get()
        self.client.force_login(self.store)
        data = {
            "warehouse": str(self.main.pk),
            "received_date": date(2099, 1, 1).isoformat(),
            "submission_key": "6f1c2b8e-1d2a-4f5b-9c3d-123456789abd",
            f"accepted_{item.pk}": "1",
        }
        response = self.client.post(reverse("purchases:receipt_create", args=[purchase.pk]), data)
        self.assertEqual(response.status_code, 400)

    def test_draft_order_cannot_be_received(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.client.force_login(self.store)
        response = self.client.get(reverse("purchases:receipt_create", args=[purchase.pk]))
        self.assertRedirects(response, reverse("purchases:purchase_detail", args=[purchase.pk]))

    def test_a_receipt_offers_pay_supplier_with_that_supplier_chosen(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a10",
                f"accepted_{purchase.items.get().pk}": "1000",
                f"rejected_{purchase.items.get().pk}": "0",
            },
        )
        receipt = PurchaseReceipt.objects.get()
        url = f"{reverse('payments:supplier_payment_create')}?supplier={self.supplier.pk}"
        self.assertContains(self.client.get(reverse("purchases:receipt_detail", args=[receipt.pk])), url)
        self.assertEqual(self.client.get(url).context["form"]["supplier"].value(), str(self.supplier.pk))

    def test_place_order_needs_the_approve_permission(self):
        row = {"raw_material": str(self.cap.pk), "ordered_qty": "10", "unit_price": "2"}
        data = {
            "supplier": str(self.supplier.pk),
            "warehouse": str(self.main.pk),
            "order_date": "2026-11-01",
            "then": "approve",
            **formset_data([{**row, "discount": "0", "tax": "0"}]),
        }
        url = reverse("purchases:purchase_create")

        self.client.force_login(self.buyer)
        self.assertNotContains(self.client.get(url), "Place order")
        self.client.post(url, data)
        self.assertEqual(PurchaseOrder.objects.get().status, PurchaseStatus.DRAFT)

        self.client.force_login(self.owner)
        self.assertContains(self.client.get(url), 'value="approve">Place order</button>')
        self.client.post(url, data)
        newest = PurchaseOrder.objects.order_by("pk").last()
        self.assertEqual((newest.status, newest.approved_by), (PurchaseStatus.APPROVED, self.owner))

    def test_cancel_with_reason(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.client.force_login(self.buyer)
        self.client.post(reverse("purchases:purchase_cancel", args=[purchase.pk]), {"reason": ""})
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.DRAFT)
        self.client.post(
            reverse("purchases:purchase_cancel", args=[purchase.pk]), {"reason": "Duplicate order"}
        )
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, PurchaseStatus.CANCELLED)


class PurchaseFlowGuideTests(PurchaseScreenTests):
    """The order page shows the steps of buying and what to do next."""

    def detail(self, purchase, user):
        self.client.force_login(user)
        return self.client.get(reverse("purchases:purchase_detail", args=[purchase.pk]))

    def receive_everything(self, purchase):
        self.client.force_login(self.store)
        item = purchase.items.get()
        self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a10",
                f"accepted_{item.pk}": "1000",
                f"rejected_{item.pk}": "0",
            },
        )

    def states(self, response):
        return [step.state for step in response.context["flow_steps"]]

    def test_a_draft_points_to_approve(self):
        self.create_order()
        response = self.detail(PurchaseOrder.objects.get(), self.owner)
        self.assertEqual(self.states(response), ["done", "now", "later", "later"])
        self.assertContains(response, "then press Approve")

    def test_an_approved_order_points_to_receiving(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        response = self.detail(purchase, self.owner)
        self.assertEqual(self.states(response), ["done", "done", "now", "later"])
        self.assertContains(response, "form below")
        self.assertContains(response, reverse("purchases:receipt_create", args=[purchase.pk]))
        self.assertContains(response, 'id="receive-stock"')

    def test_a_received_order_shows_what_is_owed_and_offers_payment(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.receive_everything(purchase)
        response = self.detail(purchase, self.owner)
        self.assertEqual(self.states(response), ["done", "done", "done", "now"])
        self.assertContains(response, "We owe this supplier PKR 2,500.00")
        self.assertContains(response, 'id="pay-supplier"')
        form = response.context["inline_forms"][0].form
        self.assertEqual(form["amount"].value(), Decimal("2500.00"))
        self.assertEqual(form["supplier"].value(), self.supplier.pk)

    def test_receiving_on_the_order_page_returns_to_the_order(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.client.force_login(self.store)
        detail = reverse("purchases:purchase_detail", args=[purchase.pk])
        response = self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a10",
                f"accepted_{purchase.items.get().pk}": "1000",
                f"rejected_{purchase.items.get().pk}": "0",
                "next": detail,
            },
        )
        self.assertRedirects(response, detail)
        self.assertEqual(PurchaseReceipt.objects.count(), 1)

    def test_a_next_page_on_another_site_is_ignored(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.client.force_login(self.store)
        response = self.client.post(
            reverse("purchases:receipt_create", args=[purchase.pk]),
            {
                "warehouse": str(self.main.pk),
                "received_date": timezone.localdate().isoformat(),
                "submission_key": "6b1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a10",
                f"accepted_{purchase.items.get().pk}": "1000",
                f"rejected_{purchase.items.get().pk}": "0",
                "next": "https://evil.example/steal",
            },
        )
        receipt = PurchaseReceipt.objects.get()
        self.assertRedirects(response, reverse("purchases:receipt_detail", args=[receipt.pk]))

    def test_paying_on_the_order_page_returns_to_the_order(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.receive_everything(purchase)
        self.client.force_login(self.owner)
        detail = reverse("purchases:purchase_detail", args=[purchase.pk])
        response = self.client.post(
            reverse("payments:supplier_payment_create"),
            {
                "supplier": str(self.supplier.pk),
                "payment_date": timezone.localdate().isoformat(),
                "amount": "2500.00",
                "paid_from": str(account_for("bank").pk),
                "submission_key": "0c1f6d0e-6f0a-4d8e-9a38-2d7c2f3b9a11",
                "next": detail,
            },
        )
        self.assertRedirects(response, detail)
        page = self.client.get(detail)
        self.assertContains(page, "Nothing is owed to this supplier.")
        self.assertNotContains(page, 'id="pay-supplier"')

    def test_someone_without_payment_rights_sees_no_amount_owed(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.approve(purchase)
        self.receive_everything(purchase)
        response = self.detail(purchase, self.store)
        self.assertNotContains(response, "We owe this supplier")
        self.assertNotContains(response, reverse("payments:supplier_payment_create"))

    def test_a_cancelled_order_has_no_steps(self):
        self.create_order()
        purchase = PurchaseOrder.objects.get()
        self.client.force_login(self.owner)
        self.client.post(
            reverse("purchases:purchase_cancel", args=[purchase.pk]), {"reason": "Ordered by mistake"}
        )
        self.assertEqual(self.detail(purchase, self.owner).context["flow_steps"], [])
