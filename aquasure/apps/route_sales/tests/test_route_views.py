"""Route screens: crew-only visibility, role permissions, and a full day through the screens."""

import uuid
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import ACCOUNTANT, OWNER_ADMIN, SALESMAN, STOREKEEPER
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.inventory.models import MovementType, StockBalance, WarehouseType
from apps.inventory.services import StockLine, post_movement
from apps.route_sales.models import DropStatus, EmployeeShortage, LoadStatus, SalesmanLoad
from apps.sales.models import SalesOrder, SalesOrderItem
from apps.sales.services import assign_order_number, confirm_order

D = Decimal
TODAY = timezone.localdate().isoformat()


class RouteFixtures:
    """A salesman, a van, stock to load and one customer (also used by the offline tests)."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", OWNER_ADMIN)
        cls.storekeeper = make_user("store", STOREKEEPER)
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.salesman_user = make_user("salesman", SALESMAN)
        cls.other_user = make_user("other", SALESMAN)
        cls.salesman = factories.employee("EMP-1", "Route Salesman", user=cls.salesman_user)
        cls.other = factories.employee("EMP-2", "Other Salesman", user=cls.other_user)
        cls.main = factories.warehouse(is_default=True)
        cls.damaged = factories.warehouse("DMG", "Damaged stock", warehouse_type=WarehouseType.DAMAGED)
        cls.van = factories.vehicle_location()
        cls.bottle = factories.returnable_variant()
        factories.price(cls.bottle, "100.00")
        post_movement(
            movement_type=MovementType.ADJUSTMENT,
            warehouse=cls.main,
            lines=[StockLine(cls.bottle, qty_in=D("100"), unit_cost=D("40"))],
            user=cls.owner,
        )
        cls.customer = factories.customer("C-1", "Customer One", credit_limit=D("5000"))

    def login(self, user):
        self.client.force_login(user)

    def create_load(self):
        self.login(self.storekeeper)
        response = self.client.post(
            reverse("route_sales:load_create"),
            {
                "load_date": TODAY,
                "salesman": self.salesman.pk,
                "driver": "",
                "vehicle_location": self.van.pk,
                "source_warehouse": self.main.pk,
                "route_area": "Model Town",
                "remarks": "",
            },
        )
        load = SalesmanLoad.objects.get()
        self.assertRedirects(response, reverse("route_sales:load_detail", args=[load.pk]))
        return load

    def issue(self, load, quantity="20"):
        self.login(self.storekeeper)
        url = reverse("route_sales:load_issue", args=[load.pk])
        self.assertContains(self.client.get(url), "Available at source")
        response = self.client.post(url, {f"qty_{self.bottle.pk}": quantity})
        self.assertRedirects(response, reverse("route_sales:load_detail", args=[load.pk]))

    def accept(self, load):
        self.login(self.salesman_user)
        self.client.post(reverse("route_sales:load_accept", args=[load.pk]))
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.ON_ROUTE)

    def drop_data(self, **overrides):
        data = {
            "customer": self.customer.pk,
            "receiver_name": "Gate keeper",
            "amount_received": "500",
            "method": "cash",
            "reference": "",
            "notes": "",
            "submission_key": str(uuid.uuid4()),
            f"delivered_{self.bottle.pk}": "5",
            f"empties_{self.bottle.container_type_id}": "",
        }
        data.update(overrides)
        return data


class RouteViewTests(RouteFixtures, TestCase):
    def load_steps(self, load):
        self.client.force_login(self.owner)
        context = self.client.get(reverse("route_sales:load_detail", args=[load.pk])).context
        return [step.state for step in context["flow_steps"]], context["next_step"]

    def inline_ids(self, load):
        self.client.force_login(self.owner)
        page = self.client.get(reverse("route_sales:load_detail", args=[load.pk]))
        return [form.css_id for form in page.context["inline_forms"]]

    def test_full_day_through_the_screens(self):
        load = self.create_load()
        states, next_step = self.load_steps(load)
        self.assertEqual(states, ["done", "now", "later", "later", "later"])
        self.assertIn("Issue stock form below", next_step)
        self.assertEqual(self.inline_ids(load), ["issue-stock"])
        self.issue(load)
        states, next_step = self.load_steps(load)
        self.assertEqual(states, ["done", "done", "now", "later", "later"])
        self.assertIn("Accept load", next_step)
        self.accept(load)
        self.assertTrue({"end-of-day", "check-in"} & set(self.inline_ids(load)))

        # Spot drop by the salesman.
        url = reverse("route_sales:drop_create", args=[load.pk])
        self.assertContains(self.client.get(url), "Empties collected")
        response = self.client.post(url, self.drop_data())
        drop = load.drops.get()
        self.assertRedirects(response, reverse("route_sales:drop_detail", args=[drop.pk]))
        self.assertEqual(drop.status, DropStatus.DELIVERED)
        self.assertContains(self.client.get(response.url), drop.invoice.invoice_number)

        # A pre-booked order planned by the storekeeper and posted by the salesman.
        order = SalesOrder(customer=self.customer, order_date=timezone.localdate(), created_by=self.owner)
        with transaction.atomic():
            assign_order_number(order)
            order.save()
        item = SalesOrderItem.objects.create(order=order, product_variant=self.bottle, quantity=D("4"))
        confirm_order(order, user=self.owner)
        self.login(self.storekeeper)
        self.client.post(reverse("route_sales:load_plan_order", args=[load.pk]), {"order": order.pk})
        planned = load.drops.get(status=DropStatus.PLANNED)
        # Once the order is on a load it can no longer be edited.
        order.refresh_from_db()
        self.assertFalse(order.is_editable)
        self.login(self.salesman_user)
        post_url = reverse("route_sales:drop_post", args=[planned.pk])
        self.assertContains(self.client.get(post_url), order.order_number)
        response = self.client.post(
            post_url,
            {
                "receiver_name": "Owner",
                "amount_received": "",
                "method": "cash",
                "reference": "",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
                f"delivered_{item.pk}": "3",
                f"returned_{item.pk}": "1",
                f"undelivered_{item.pk}": "",
                f"empties_{self.bottle.container_type_id}": "2",
            },
        )
        self.assertRedirects(response, reverse("route_sales:drop_detail", args=[planned.pk]))

        # Check-in: 20 loaded, 8 sold, 12 left: 10 good, 1 damaged, 1 short; 2 empties handed in.
        self.login(self.storekeeper)
        check_url = reverse("route_sales:load_check_in", args=[load.pk])
        self.assertContains(self.client.get(check_url), "Left on vehicle")
        load_item = load.items.get()
        counts = {
            "damaged_location": self.damaged.pk,
            "notes": "",
            f"returned_{load_item.pk}": "10",
            f"damaged_{load_item.pk}": "1",
            f"short_{load_item.pk}": "1",
            f"creturned_{self.bottle.container_type_id}": "2",
            f"cdamaged_{self.bottle.container_type_id}": "",
            f"cshort_{self.bottle.container_type_id}": "",
        }
        bad = dict(counts, **{f"short_{load_item.pk}": ""})
        self.assertContains(self.client.post(check_url, bad), "leaves 12", status_code=400)
        self.assertRedirects(
            self.client.post(check_url, counts), reverse("route_sales:load_detail", args=[load.pk])
        )
        self.assertEqual(StockBalance.objects.get(warehouse=self.van).quantity_on_hand, D("0"))
        states, next_step = self.load_steps(load)
        self.assertEqual(states, ["done", "done", "done", "done", "now"])
        self.assertIn("Settle cash", next_step)
        self.assertEqual(self.inline_ids(load), ["settle-cash"])
        self.login(self.storekeeper)

        # The storekeeper cannot settle cash; the accountant can.
        settle_url = reverse("route_sales:load_settle", args=[load.pk])
        self.assertEqual(self.client.get(settle_url).status_code, 403)
        self.login(self.accountant)
        self.assertContains(self.client.get(settle_url), "PKR 500.00")
        response = self.client.post(settle_url, {"cash_handed_over": "450", "notes": ""})
        self.assertRedirects(response, reverse("route_sales:load_detail", args=[load.pk]))
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.SETTLED)
        cash_short = EmployeeShortage.objects.get(shortage_type="cash")
        self.assertEqual(cash_short.amount, D("50.00"))

        # Only the owner waives a shortage.
        waive_url = reverse("route_sales:shortage_waive", args=[cash_short.pk])
        self.assertEqual(self.client.post(waive_url, {"reason": "x"}).status_code, 403)
        self.login(self.owner)
        self.client.post(waive_url, {"reason": "Counting error"})
        cash_short.refresh_from_db()
        self.assertEqual(cash_short.status, "waived")
        self.assertEqual(self.client.get(reverse("route_sales:load_detail", args=[load.pk])).status_code, 200)

    def booked_order(self):
        order = SalesOrder(customer=self.customer, order_date=timezone.localdate(), created_by=self.owner)
        with transaction.atomic():
            assign_order_number(order)
            order.save()
        SalesOrderItem.objects.create(order=order, product_variant=self.bottle, quantity=D("4"))
        return confirm_order(order, user=self.owner)

    def test_an_order_is_put_on_a_load_from_the_order_page(self):
        order = self.booked_order()
        self.login(self.storekeeper)
        url = reverse("route_sales:order_put_on_load", args=[order.pk])
        detail_url = reverse("sales:order_detail", args=[order.pk])
        self.assertContains(self.client.get(detail_url), url)
        self.assertContains(self.client.get(url), "There is no load to put this order on")

        load = self.create_load()
        self.login(self.storekeeper)
        page = self.client.get(url)
        self.assertContains(page, load.load_number)
        self.assertRedirects(self.client.post(url, {"load": load.pk}), detail_url)
        self.assertEqual(load.drops.get().order, order)
        self.assertContains(self.client.get(detail_url), load.load_number)
        # The order is already planned, so the button goes and a second try is refused.
        self.assertNotContains(self.client.get(detail_url), url)
        self.assertContains(self.client.post(url, {"load": load.pk}), "already planned", status_code=400)

    def test_a_salesman_cannot_put_an_order_on_a_load(self):
        order = self.booked_order()
        self.login(self.salesman_user)
        url = reverse("route_sales:order_put_on_load", args=[order.pk])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_the_first_delivery_of_the_salesman_accepts_the_load(self):
        load = self.create_load()
        self.issue(load)
        url = reverse("route_sales:drop_create", args=[load.pk])
        self.login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login(self.salesman_user)
        self.assertContains(self.client.get(reverse("route_sales:load_detail", args=[load.pk])), url)
        self.assertContains(self.client.get(url), "Empties collected")
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.ISSUED)
        self.client.post(url, self.drop_data())
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.ON_ROUTE)
        self.assertEqual(load.accepted_at, load.drops.get().delivered_at)

    def test_end_of_day_checks_in_and_settles_together(self):
        load = self.create_load()
        self.issue(load)
        self.accept(load)
        self.client.post(reverse("route_sales:drop_create", args=[load.pk]), self.drop_data())
        url = reverse("route_sales:end_of_day", args=[load.pk])
        detail = reverse("route_sales:load_detail", args=[load.pk])
        for user in (self.storekeeper, self.accountant):
            self.login(user)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.owner)
        self.assertContains(self.client.get(detail), url)
        self.assertContains(self.client.get(url), "Cash to hand over: PKR 500.00")
        item = load.items.get()
        data = {
            "damaged_location": "",
            "notes": "",
            "cash_handed_over": "500",
            f"returned_{item.pk}": "14",
            f"damaged_{item.pk}": "",
            f"short_{item.pk}": "",
        }
        # A count that does not add up saves neither the stock nor the cash.
        self.assertContains(self.client.post(url, data), "leaves 15", status_code=400)
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.ON_ROUTE)
        data[f"returned_{item.pk}"] = "15"
        self.assertRedirects(self.client.post(url, data), detail)
        load.refresh_from_db()
        self.assertEqual(load.status, LoadStatus.SETTLED)

    def test_salesman_sees_only_their_own_loads(self):
        load = self.create_load()
        self.issue(load)
        self.login(self.other_user)
        self.assertEqual(self.client.get(reverse("route_sales:load_detail", args=[load.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("route_sales:load_list")), load.load_number)
        self.assertEqual(
            self.client.post(reverse("route_sales:load_accept", args=[load.pk])).status_code, 404
        )
        self.login(self.salesman_user)
        self.assertContains(self.client.get(reverse("route_sales:load_list")), load.load_number)

    def test_other_salesman_cannot_post_drops_on_the_load(self):
        load = self.create_load()
        self.issue(load)
        self.accept(load)
        self.login(self.other_user)
        url = reverse("route_sales:drop_create", args=[load.pk])
        self.assertEqual(self.client.post(url, self.drop_data()).status_code, 404)
        self.assertFalse(load.drops.exists())

    def test_salesman_cannot_issue_or_check_in(self):
        load = self.create_load()
        self.login(self.salesman_user)
        self.assertEqual(self.client.get(reverse("route_sales:load_issue", args=[load.pk])).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("route_sales:load_check_in", args=[load.pk])).status_code, 403
        )
        self.assertEqual(self.client.get(reverse("route_sales:load_create")).status_code, 403)

    def test_drop_errors_are_shown_and_nothing_is_posted(self):
        load = self.create_load()
        self.issue(load, "3")
        self.accept(load)
        response = self.client.post(
            reverse("route_sales:drop_create", args=[load.pk]), self.drop_data(receiver_name="")
        )
        self.assertContains(response, "who received the goods", status_code=400)
        response = self.client.post(
            reverse("route_sales:drop_create", args=[load.pk]),
            self.drop_data(**{f"delivered_{self.bottle.pk}": "4"}),
        )
        self.assertContains(response, "Not enough", status_code=400)
        self.assertFalse(load.drops.exists())

    def test_list_pages_open(self):
        self.login(self.owner)
        for name in (
            "route_sales:load_list",
            "route_sales:load_create",
            "route_sales:drop_list",
            "route_sales:shortage_list",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_second_click_on_a_posting_form_does_not_post_twice(self):
        load = self.create_load()
        self.issue(load, "3")
        self.accept(load)
        data = self.drop_data(**{f"delivered_{self.bottle.pk}": "1", "amount_received": "100"})
        url = reverse("route_sales:drop_create", args=[load.pk])
        first, second = self.client.post(url, data), self.client.post(url, data)
        self.assertEqual(first.url, second.url)
        self.assertEqual(load.drops.count(), 1)

        self.login(self.storekeeper)
        item = load.items.get()
        counts = {
            "damaged_location": "",
            "notes": "",
            f"returned_{item.pk}": "2",
            f"damaged_{item.pk}": "",
            f"short_{item.pk}": "",
        }
        check_url = reverse("route_sales:load_check_in", args=[load.pk])
        detail_url = reverse("route_sales:load_detail", args=[load.pk])
        self.assertRedirects(self.client.post(check_url, counts), detail_url)
        self.assertRedirects(self.client.post(check_url, counts), detail_url)
        self.assertEqual(StockBalance.objects.get(warehouse=self.main).quantity_on_hand, D("99"))

    # Route messages use "delivery", and a salesman's Home leads to his loads.

    def test_accept_and_delivery_messages_say_delivery(self):
        load = self.create_load()
        self.issue(load)
        self.login(self.salesman_user)
        response = self.client.post(reverse("route_sales:load_accept", args=[load.pk]), follow=True)
        self.assertContains(response, f"Load {load.load_number} accepted. You can now record deliveries.")
        response = self.client.post(
            reverse("route_sales:drop_create", args=[load.pk]), self.drop_data(), follow=True
        )
        drop = load.drops.get()
        self.assertContains(response, f"Delivery saved ({drop.delivery_number}).")
        self.assertNotContains(response, "posted.")

    def test_salesman_home_offers_his_loads(self):
        self.login(self.salesman_user)
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, f'href="{reverse("route_sales:load_list")}"><span class="quick-icon">')
        self.assertContains(response, "</span>Salesman loads</a>")
        self.assertNotContains(response, "Your account has no work areas yet")
