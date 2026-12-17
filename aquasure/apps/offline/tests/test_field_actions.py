"""Deliveries made on the road and sent later (docs/offline-design.md, phase 3: field actions).

A saved copy of a delivery form is opened again and again on a phone, and the server may have moved
on since it was saved. These tests cover what that can do, and what it must not.
"""

import importlib
import inspect
import json
import pkgutil
import re
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django import forms
from django.conf import settings
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

import apps
from apps.accounting.services import close_period, period_for
from apps.core.tests import factories
from apps.customers.models import WALK_IN
from apps.offline.middleware import ENTRY_KEY_FIELDS
from apps.offline.models import OfflineEntry
from apps.offline.rules import FIELD_ACTION_URL_NAMES, ONLINE_ONLY, QUEUE, entry_mode
from apps.route_sales.models import Delivery, DropStatus, LoadStatus, SalesmanLoad
from apps.route_sales.offline import field_pages
from apps.route_sales.tests.test_route_views import RouteFixtures
from apps.sales.models import SalesOrder, SalesOrderItem
from apps.sales.services import assign_order_number, confirm_order

D = Decimal
TODAY = timezone.localdate()


class FieldActionTestCase(RouteFixtures, TestCase):
    def setUp(self):
        self.load = self.create_load()
        self.issue(self.load)  # 20 bottles on the vehicle
        self.accept(self.load)  # leaves the salesman signed in
        self.spot_url = reverse("route_sales:drop_create", args=[self.load.pk])
        self.second_customer = factories.customer("C-2", "Customer Two", credit_limit=D("5000"))

    def send(self, url, data=None, *, entry_id=None, made_at=None):
        """Post as a phone does: an entry number (and the phone's time) in the headers, JSON back."""
        headers = {"X-Offline-Entry-Id": str(entry_id or uuid.uuid4())}
        if made_at is not None:
            headers["X-Offline-Made-At"] = made_at.isoformat()
        response = self.client.post(url, data or {}, headers=headers)
        return response, json.loads(response.content)

    @property
    def delivered(self):
        """The name of the delivered-quantity field of the bottle on the spot-delivery form."""
        return f"delivered_{self.bottle.pk}"

    def plan_order(self, quantity="4"):
        order = SalesOrder(customer=self.customer, order_date=TODAY, created_by=self.owner)
        with transaction.atomic():
            assign_order_number(order)
            order.save()
        item = SalesOrderItem.objects.create(order=order, product_variant=self.bottle, quantity=D(quantity))
        confirm_order(order, user=self.owner)
        self.login(self.storekeeper)
        self.client.post(reverse("route_sales:load_plan_order", args=[self.load.pk]), {"order": order.pk})
        self.login(self.salesman_user)
        return order, item, self.load.drops.get(status=DropStatus.PLANNED)


class WhatMayBeQueuedTests(FieldActionTestCase):
    def test_only_the_two_delivery_forms_are_queued_among_the_pages_of_a_record(self):
        pk = self.load.pk
        self.assertEqual(entry_mode(reverse("route_sales:drop_create", args=[pk])), QUEUE)
        self.assertEqual(entry_mode(reverse("route_sales:drop_post", args=[pk])), QUEUE)
        for name in (
            "load_accept",
            "load_check_in",
            "load_settle",
            "load_issue",
            "load_cancel",
            "drop_cancel",
        ):
            with self.subTest(name=name):
                self.assertEqual(entry_mode(reverse(f"route_sales:{name}", args=[pk])), ONLINE_ONLY)
        self.assertEqual(FIELD_ACTION_URL_NAMES, {"route_sales:drop_create", "route_sales:drop_post"})

    def test_the_delivery_form_is_marked_to_be_kept(self):
        self.assertContains(self.client.get(self.spot_url), 'data-offline="queue"')

    def test_the_server_refuses_what_stays_online_only_even_if_a_device_sends_it(self):
        for name in ("load_accept", "load_check_in", "load_settle", "load_issue", "load_cancel"):
            with self.subTest(name=name):
                _, answer = self.send(reverse(f"route_sales:{name}", args=[self.load.pk]))
                self.assertEqual(answer["status"], "refused")
                self.assertIn("internet", answer["reasons"][0])
        self.assertFalse(OfflineEntry.objects.exists())


class SendingDeliveriesTests(FieldActionTestCase):
    def test_two_deliveries_made_from_one_saved_copy_are_two_deliveries(self):
        """The saved page carries one key. Both entries hold it, so it must not make the second a repeat."""
        saved_key = str(uuid.uuid4())
        first, second = uuid.uuid4(), uuid.uuid4()
        _, one = self.send(self.spot_url, self.drop_data(submission_key=saved_key), entry_id=first)
        _, two = self.send(
            self.spot_url,
            self.drop_data(
                submission_key=saved_key,
                customer=self.second_customer.pk,
                **{self.delivered: "3"},
            ),
            entry_id=second,
        )
        self.assertEqual((one["status"], two["status"]), ("sent", "sent"))
        drops = list(self.load.drops.order_by("pk"))
        self.assertEqual([drop.customer for drop in drops], [self.customer, self.second_customer])
        self.assertEqual({drop.submission_key for drop in drops}, {first, second})
        self.assertEqual(self.load.items.get().sold_qty, D("8"))
        self.assertEqual(OfflineEntry.objects.count(), 2)

    def test_the_same_entry_sent_again_is_posted_once(self):
        entry_id = uuid.uuid4()
        _, first = self.send(self.spot_url, self.drop_data(), entry_id=entry_id)
        _, again = self.send(self.spot_url, self.drop_data(), entry_id=entry_id)
        self.assertEqual((first["status"], again["status"], again.get("repeat")), ("sent", "sent", True))
        self.assertEqual(self.load.drops.count(), 1)
        self.assertEqual(self.load.items.get().sold_qty, D("5"))

    def test_a_pre_booked_delivery_is_posted_once(self):
        order, item, planned = self.plan_order()
        url = reverse("route_sales:drop_post", args=[planned.pk])
        data = {
            "receiver_name": "Owner",
            "amount_received": "",
            "method": "cash",
            "reference": "",
            "notes": "",
            "submission_key": str(uuid.uuid4()),
            f"delivered_{item.pk}": "4",
        }
        _, first = self.send(url, data)
        self.assertEqual(first["status"], "sent", first)
        planned.refresh_from_db()
        self.assertEqual(planned.status, DropStatus.DELIVERED)
        self.assertEqual(planned.invoice.order, order)

        # Another entry for the same planned drop (a second tap on the saved copy) is refused.
        _, second = self.send(url, data)
        self.assertEqual(second["status"], "refused")
        self.assertEqual(self.load.drops.count(), 1)
        self.assertEqual(OfflineEntry.objects.count(), 1)

    def test_a_delivery_sent_after_the_check_in_is_refused_with_the_reason(self):
        item = self.load.items.get()
        self.login(self.storekeeper)
        self.client.post(
            reverse("route_sales:load_check_in", args=[self.load.pk]),
            {"damaged_location": self.damaged.pk, "notes": "", f"returned_{item.pk}": "20"},
        )
        self.load.refresh_from_db()
        self.assertEqual(self.load.status, LoadStatus.CHECKED_IN)

        self.login(self.salesman_user)
        _, answer = self.send(self.spot_url, self.drop_data())
        self.assertEqual(answer["status"], "refused")
        self.assertIn("checked in", answer["reasons"][0])
        self.assertFalse(self.load.drops.exists())
        self.assertFalse(OfflineEntry.objects.exists())

    def test_somebody_who_is_not_on_the_load_is_refused(self):
        self.login(self.other_user)
        _, answer = self.send(self.spot_url, self.drop_data())
        self.assertEqual(answer["status"], "refused")
        self.assertFalse(self.load.drops.exists())

    def test_more_than_is_on_the_vehicle_is_refused_and_nothing_is_posted(self):
        self.send(self.spot_url, self.drop_data(**{self.delivered: "15"}))
        _, answer = self.send(self.spot_url, self.drop_data(**{self.delivered: "15"}))
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(self.load.drops.count(), 1)
        self.assertEqual(self.load.items.get().sold_qty, D("15"))
        self.assertEqual(OfflineEntry.objects.count(), 1)


class GoodsThatLeftTheVehicleTests(FieldActionTestCase):
    """The list of products is rebuilt from the vehicle's stock; a saved copy can list one that is gone."""

    def sell_everything(self):
        _, answer = self.send(self.spot_url, self.drop_data(**{self.delivered: "20"}))
        self.assertEqual(answer["status"], "sent", answer)

    def test_a_quantity_for_goods_that_are_gone_is_refused_not_left_out(self):
        self.sell_everything()
        _, answer = self.send(self.spot_url, self.drop_data(**{self.delivered: "2"}))
        self.assertEqual(answer["status"], "refused")
        self.assertIn("no longer on this vehicle", " ".join(answer["reasons"]))
        self.assertEqual(self.load.drops.count(), 1)
        self.assertEqual(OfflineEntry.objects.count(), 1)

    def test_the_same_applies_to_a_form_sent_online(self):
        self.sell_everything()
        response = self.client.post(self.spot_url, self.drop_data(**{self.delivered: "2"}))
        self.assertContains(response, "no longer on this vehicle", status_code=400)
        self.assertEqual(self.load.drops.count(), 1)

    def test_an_empty_or_zero_quantity_for_goods_that_are_gone_is_not_an_error(self):
        self.sell_everything()
        _, answer = self.send(
            self.spot_url,
            self.drop_data(
                **{
                    self.delivered: "0",
                    "amount_received": "100",
                    "receiver_name": "",
                }
            ),
        )
        self.assertEqual(answer["status"], "sent", answer)  # only a payment collected


class TimeOfDeliveryTests(FieldActionTestCase):
    def move_acceptance_back(self, **ago):
        SalesmanLoad.objects.filter(pk=self.load.pk).update(accepted_at=timezone.now() - timedelta(**ago))
        self.load.refresh_from_db()

    def test_the_time_on_the_phone_dates_the_delivery(self):
        self.move_acceptance_back(days=3)
        made_at = timezone.now() - timedelta(hours=5)
        _, answer = self.send(self.spot_url, self.drop_data(), made_at=made_at)
        self.assertEqual(answer["status"], "sent", answer)
        drop = self.load.drops.get()
        self.assertLess(abs(drop.delivered_at - made_at), timedelta(seconds=1))
        self.assertEqual(drop.invoice.invoice_date, timezone.localdate(made_at))

    def test_a_time_in_the_future_is_taken_as_now(self):
        _, answer = self.send(self.spot_url, self.drop_data(), made_at=timezone.now() + timedelta(days=2))
        self.assertEqual(answer["status"], "sent", answer)
        self.assertLess(abs(self.load.drops.get().delivered_at - timezone.now()), timedelta(minutes=1))

    def test_a_time_long_ago_is_not_trusted(self):
        self.move_acceptance_back(days=40)
        _, answer = self.send(self.spot_url, self.drop_data(), made_at=timezone.now() - timedelta(days=20))
        self.assertEqual(answer["status"], "sent", answer)
        self.assertLess(abs(self.load.drops.get().delivered_at - timezone.now()), timedelta(minutes=1))

    def test_a_time_before_the_load_was_accepted_is_moved_to_the_acceptance(self):
        _, answer = self.send(self.spot_url, self.drop_data(), made_at=timezone.now() - timedelta(hours=5))
        self.assertEqual(answer["status"], "sent", answer)
        self.assertEqual(self.load.drops.get().delivered_at, self.load.accepted_at)

    @mock.patch("apps.offline.middleware.MAX_DEVICE_AGE", timedelta(days=90))
    def test_a_delivery_made_in_a_month_that_is_closed_by_now_is_refused(self):
        self.move_acceptance_back(days=60)
        last_day = TODAY.replace(day=1) - timedelta(days=1)
        close_period(period_for(last_day), user=self.owner)
        made_at = timezone.make_aware(datetime.combine(last_day, time(12, 0)))
        _, answer = self.send(self.spot_url, self.drop_data(), made_at=made_at)
        self.assertEqual(answer["status"], "refused")
        self.assertIn("closed", " ".join(answer["reasons"]))
        self.assertFalse(Delivery.objects.exists())
        self.assertFalse(OfflineEntry.objects.exists())


class PagesToSaveTests(FieldActionTestCase):
    def test_a_salesman_gets_the_pages_of_the_load_they_are_out_with(self):
        _, _, planned = self.plan_order()
        self.assertEqual(
            field_pages(self.salesman_user),
            [
                reverse("route_sales:load_detail", args=[self.load.pk]),
                reverse("route_sales:drop_create", args=[self.load.pk]),
                reverse("route_sales:drop_post", args=[planned.pk]),
            ],
        )

    def test_nobody_else_gets_them(self):
        self.assertEqual(field_pages(self.other_user), [])  # another salesman's load
        self.assertEqual(field_pages(self.storekeeper), [])  # may not record a delivery

    def test_a_load_that_is_not_on_route_is_left_out(self):
        item = self.load.items.get()
        self.login(self.storekeeper)
        self.client.post(
            reverse("route_sales:load_check_in", args=[self.load.pk]),
            {"damaged_location": self.damaged.pk, "notes": "", f"returned_{item.pk}": "20"},
        )
        self.assertEqual(field_pages(self.salesman_user), [])

    def test_the_session_answer_lists_them_only_when_asked(self):
        url = reverse("offline:session")
        asked = self.client.get(url, {"field": "1"}).json()
        self.assertIn(reverse("route_sales:drop_create", args=[self.load.pk]), asked["field_pages"])
        self.assertNotIn("field_pages", self.client.get(url).json())
        self.assertNotIn("form_pages", asked)
        self.client.logout()
        self.assertNotIn("field_pages", self.client.get(url, {"field": "1"}).json())


class OneTimeKeyTests(TestCase):
    def test_every_hidden_one_time_key_in_the_project_is_named_in_the_middleware(self):
        """A form with a key the middleware does not know would repeat it on every saved copy."""
        found = set()
        for module_info in pkgutil.walk_packages(apps.__path__, "apps."):
            last = module_info.name.rsplit(".", 1)[-1]
            if "forms" not in last or ".tests" in module_info.name:
                continue
            module = importlib.import_module(module_info.name)
            for obj in vars(module).values():
                if inspect.isclass(obj) and issubclass(obj, forms.BaseForm):
                    found |= {
                        name
                        for name, field in getattr(obj, "base_fields", {}).items()
                        if isinstance(field, forms.UUIDField)
                    }
        self.assertTrue(found, "the scan found no keys, so it is not looking in the right place")
        self.assertLessEqual(found, set(ENTRY_KEY_FIELDS))

    def test_the_page_script_gives_a_saved_copy_new_keys_for_the_same_fields(self):
        """A copy saved after its page was sent holds a used key; sent as it is, the new delivery is lost."""
        source = (Path(settings.BASE_DIR) / "static" / "js" / "pwa.js").read_text(encoding="utf-8")
        match = re.search(r"const KEY_FIELDS = \[(.*?)\];", source)
        self.assertTrue(match, "pwa.js lists no key fields")
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', match.group(1))), set(ENTRY_KEY_FIELDS))
        self.assertIn("newKeys(document)", source)  # on a saved copy, when the page opens
        self.assertIn("newKeys(form)", source)  # after a form kept on the device is cleared


class WalkInDeliveryTests(FieldActionTestCase):
    """A bottle cannot stay with a walk-in on the road either, unless a name and phone are given."""

    def setUp(self):
        super().setUp()
        self.walk_in = factories.customer("WALK", "Walk-in", customer_type=WALK_IN)

    def data(self, **extra):
        return self.drop_data(customer=self.walk_in.pk, **extra)

    def test_refused_on_the_page_and_when_sent_later(self):
        response = self.client.post(self.spot_url, self.data())
        self.assertContains(response, "would leave with a walk-in", status_code=400)
        _, answer = self.send(self.spot_url, self.data())
        self.assertEqual(answer["status"], "refused", answer)
        self.assertFalse(self.load.drops.exists())

    def test_a_name_and_phone_make_the_customer(self):
        _, answer = self.send(self.spot_url, self.data(new_name="Ahmed", new_phone="03001234567"))
        self.assertEqual(answer["status"], "sent", answer)
        self.assertEqual(self.load.drops.get().customer.name, "Ahmed")
