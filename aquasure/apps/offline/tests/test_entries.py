"""Entries kept on a device and sent later: the server side (docs/offline-design.md, phase 2)."""

import json
import uuid
from unittest import mock

from django.contrib.messages import get_messages
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.services import account_for
from apps.accounts.roles import ACCOUNTANT, AUDITOR
from apps.core.tests.helpers import make_user
from apps.expenses.models import Expense, ExpenseStatus, PaymentMode
from apps.expenses.tests.test_expenses import ExpenseFixtures
from apps.offline.models import OfflineEntry
from apps.offline.rules import ONLINE_ONLY, QUEUE, entry_mode, form_pages

TODAY = timezone.localdate()


class EntryTestCase(ExpenseFixtures, TestCase):
    def setUp(self):
        self.client.force_login(self.accountant)
        self.url = reverse("expenses:expense_create")

    def data(self, **changes):
        data = {
            "category": self.rent.pk,
            "expense_date": TODAY.isoformat(),
            "description": "Warehouse rent",
            "payee": "Landlord",
            "amount": "30000",
            "payment_mode": PaymentMode.UNPAID,
            "paid_from": account_for("cash_in_hand").pk,
            "load": "",
            "receipt_reference": "R-11",
        }
        data.update(changes)
        return data

    def send(self, url, data=None, *, entry_id=None, client=None):
        """Post as a device does: an entry number in the header, and an answer in JSON."""
        response = (client or self.client).post(
            url, data or {}, headers={"X-Offline-Entry-Id": str(entry_id or uuid.uuid4())}
        )
        return response, json.loads(response.content)


class SendingOnceTests(EntryTestCase):
    def test_an_entry_kept_on_a_device_is_saved_but_never_approved(self):
        _response, answer = self.send(self.url, self.data(then="approve"))
        self.assertEqual(answer["status"], "sent")
        self.assertIn("Saved, not approved", answer["message"])
        self.assertEqual(Expense.objects.get().status, ExpenseStatus.DRAFT)

    def test_entry_is_posted_and_a_repeat_gets_the_first_answer_without_posting_again(self):
        entry_id = uuid.uuid4()
        response, answer = self.send(self.url, self.data(), entry_id=entry_id)
        expense = Expense.objects.get()
        self.assertEqual((response.status_code, answer["status"]), (200, "sent"))
        self.assertEqual(answer["location"], reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertEqual(OfflineEntry.objects.count(), 1)

        response, again = self.send(self.url, self.data(), entry_id=entry_id)  # a dropped answer, sent again
        self.assertEqual((again["status"], again["repeat"]), ("sent", True))
        self.assertEqual(again["location"], answer["location"])
        self.assertEqual(Expense.objects.count(), 1)
        self.assertEqual(OfflineEntry.objects.count(), 1)

    def test_the_success_message_is_not_left_for_the_next_page(self):
        self.send(self.url, self.data())
        page = self.client.get(reverse("expenses:expense_list"))
        self.assertEqual(list(get_messages(page.wsgi_request)), [])
        self.assertNotContains(page, "alert-success")

    def test_the_same_number_from_two_people_is_two_entries(self):
        other = make_user("second-accountant", ACCOUNTANT)
        entry_id = uuid.uuid4()
        self.send(self.url, self.data(), entry_id=entry_id)
        second = Client()
        second.force_login(other)
        _, answer = self.send(self.url, self.data(description="Another"), entry_id=entry_id, client=second)
        self.assertEqual((answer["status"], answer.get("repeat")), ("sent", None))
        self.assertEqual(Expense.objects.count(), 2)
        self.assertEqual(OfflineEntry.objects.count(), 2)

    def test_a_failure_inside_the_view_leaves_nothing_and_can_be_tried_again(self):
        client = Client(raise_request_exception=False)
        client.force_login(self.accountant)
        entry_id = uuid.uuid4()
        with mock.patch("apps.expenses.views.ExpenseCreateView.post", side_effect=RuntimeError("boom")):
            response, answer = self.send(self.url, self.data(), entry_id=entry_id, client=client)
        self.assertEqual((response.status_code, answer["status"]), (200, "try_again"))
        self.assertFalse(OfflineEntry.objects.exists())
        _, answer = self.send(self.url, self.data(), entry_id=entry_id)
        self.assertEqual(answer["status"], "sent")
        self.assertEqual(Expense.objects.count(), 1)


class RefusedEntryTests(EntryTestCase):
    def test_a_form_with_errors_is_refused_with_the_reason_and_leaves_no_row(self):
        entry_id = uuid.uuid4()
        bad = self.data(payment_mode=PaymentMode.PAID, paid_from="")
        response, answer = self.send(self.url, bad, entry_id=entry_id)
        self.assertEqual((response.status_code, answer["status"]), (200, "refused"))
        self.assertTrue(answer["reasons"])
        self.assertFalse(Expense.objects.exists())
        self.assertFalse(OfflineEntry.objects.exists())

        # The same entry, corrected, is a new try and not a repeat of the refused one.
        _, answer = self.send(self.url, self.data(), entry_id=entry_id)
        self.assertEqual((answer["status"], answer.get("repeat")), ("sent", None))

    def test_field_errors_name_the_field(self):
        _, answer = self.send(self.url, self.data(description=""))
        self.assertEqual(answer["status"], "refused")
        self.assertTrue(
            any(reason.startswith("What it was for") for reason in answer["reasons"]), answer["reasons"]
        )

    def test_a_redirect_with_an_error_message_is_refused_not_sent(self):
        """The approve button answers a refusal with a redirect too; only the message tells them apart.

        Approving is online-only, so it is allowed through here to test how its answer is sorted.
        """
        expense = self.expense()
        approve = reverse("expenses:expense_approve", args=[expense.pk])
        with mock.patch("apps.offline.middleware.entry_mode", return_value=QUEUE):
            _, first = self.send(approve)
            self.assertEqual(first["status"], "sent")
            _, second = self.send(approve)  # already approved
        self.assertEqual(second["status"], "refused")
        self.assertTrue(second["reasons"])
        self.assertEqual(OfflineEntry.objects.count(), 1)

    def test_somebody_who_may_not_do_it_is_refused(self):
        self.client.force_login(make_user("auditor", AUDITOR))
        _, answer = self.send(self.url, self.data())
        self.assertEqual(answer["status"], "refused")
        self.assertIn("not allowed", answer["reasons"][0])
        self.assertFalse(OfflineEntry.objects.exists())

    def test_a_record_that_is_gone_is_refused(self):
        with mock.patch("apps.offline.middleware.entry_mode", return_value=QUEUE):
            _, answer = self.send(reverse("expenses:expense_approve", args=[999999]))
        self.assertEqual(answer["status"], "refused")
        self.assertIn("does not exist", answer["reasons"][0])

    def test_actions_on_a_record_are_online_only_even_if_the_device_sends_them(self):
        expense = self.expense()
        for name in ("expenses:expense_approve", "expenses:expense_cancel"):
            with self.subTest(name=name):
                _, answer = self.send(reverse(name, args=[expense.pk]))
                self.assertEqual(answer["status"], "refused")
                self.assertIn("internet", answer["reasons"][0])
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.DRAFT)
        self.assertFalse(OfflineEntry.objects.exists())

    def test_month_close_and_payroll_are_online_only_even_if_the_device_sends_them(self):
        for name in ("accounting:period_close", "payroll:payroll_pay", "payroll:period_prepare"):
            with self.subTest(name=name):
                _, answer = self.send(reverse(name, args=[1]))
                self.assertEqual(answer["status"], "refused")
                self.assertIn("internet", answer["reasons"][0])
        self.assertFalse(OfflineEntry.objects.exists())

    def test_only_posting_is_accepted(self):
        response = self.client.get(self.url, headers={"X-Offline-Entry-Id": str(uuid.uuid4())})
        self.assertEqual(json.loads(response.content)["status"], "refused")

    def test_a_number_that_is_not_a_number_is_refused(self):
        response = self.client.post(self.url, self.data(), headers={"X-Offline-Entry-Id": "not-a-number"})
        self.assertEqual(json.loads(response.content)["status"], "refused")
        self.assertFalse(Expense.objects.exists())


class SessionAndTokenTests(EntryTestCase):
    def test_a_signed_out_device_is_told_to_sign_in_and_nothing_is_posted(self):
        self.client.logout()
        response, answer = self.send(self.url, self.data())
        self.assertEqual((response.status_code, answer["status"]), (401, "sign_in_needed"))
        self.assertFalse(Expense.objects.exists())

    def test_a_form_token_that_was_not_accepted_is_tried_again_not_refused(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.accountant)
        response, answer = self.send(self.url, self.data(), client=strict)
        self.assertEqual((response.status_code, answer["status"]), (200, "try_again"))
        self.assertFalse(OfflineEntry.objects.exists())

    def test_a_fresh_token_from_the_session_answer_is_accepted(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.accountant)
        info = strict.get(reverse("offline:session")).json()
        response = strict.post(
            self.url,
            self.data(),
            headers={"X-Offline-Entry-Id": str(uuid.uuid4()), "X-CSRFToken": info["csrf_token"]},
        )
        self.assertEqual(json.loads(response.content)["status"], "sent")

    def test_session_answer_says_who_is_signed_in(self):
        response = self.client.get(reverse("offline:session"))
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response.json()["user_id"], self.accountant.pk)
        self.assertEqual(response.json()["username"], "accountant")
        self.assertTrue(response.json()["csrf_token"])

    def test_session_answer_is_empty_for_somebody_signed_out(self):
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("offline:session")).json(),
            {"user_id": None, "username": "", "csrf_token": ""},
        )


class OrdinaryRequestsTests(EntryTestCase):
    def test_a_request_without_the_header_is_not_touched(self):
        response = self.client.post(self.url, self.data())
        expense = Expense.objects.get()
        self.assertRedirects(response, reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertFalse(OfflineEntry.objects.exists())
        self.assertEqual(self.client.post(self.url, self.data(description="")).status_code, 400)


class FormMarkTests(EntryTestCase):
    def test_a_form_that_adds_something_may_be_kept_on_the_device(self):
        self.assertContains(self.client.get(self.url), 'data-offline="queue"')

    def test_actions_on_a_record_are_marked_online_only(self):
        expense = self.expense()
        detail = self.client.get(reverse("expenses:expense_detail", args=[expense.pk]))
        self.assertContains(detail, 'data-offline="online-only"')
        self.assertNotContains(detail, 'data-offline="queue"')

    def test_a_record_edit_page_is_marked_to_be_kept(self):
        expense = self.expense()
        edit = self.client.get(reverse("expenses:expense_update", args=[expense.pk]))
        self.assertContains(edit, 'data-offline="queue"')
        self.assertNotContains(edit, 'data-offline="online-only"')

    def test_rules(self):
        self.assertEqual(entry_mode(self.url), QUEUE)
        self.assertEqual(entry_mode("/app/expenses/1/approve/"), ONLINE_ONLY)
        self.assertEqual(entry_mode("/app/expenses/1/edit/"), QUEUE)  # its view refuses a stale page
        self.assertEqual(entry_mode("/app/accounting/periods/1/close/"), ONLINE_ONLY)
        self.assertEqual(entry_mode("/app/no/such/page/"), ONLINE_ONLY)


class WaitingPageTests(EntryTestCase):
    def test_page_is_for_signed_in_people_and_is_in_the_menu(self):
        page = self.client.get(reverse("offline:waiting"))
        self.assertContains(page, "Waiting to send")
        self.assertContains(page, f'data-user-id="{self.accountant.pk}"')
        self.assertContains(self.client.get(reverse("dashboard:home")), "data-waiting-count")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("offline:waiting")).status_code, 302)

    def test_pages_load_the_queue_script_before_the_page_script(self):
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertLess(html.index("/app/outbox.js"), html.index("pwa.js"))
        self.assertIn('data-session-url="/app/offline/session/"', html)
        self.assertIn(f'data-user-id="{self.accountant.pk}"', html)

    def test_queue_script_is_public_javascript_that_is_always_rechecked(self):
        response = self.client.get(reverse("offline:outbox_script"))
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "text/javascript"))
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertIn("AquaOutbox", response.content.decode())


class SavedForOfflineTests(EntryTestCase):
    def test_the_page_script_names_the_waiting_list_script_so_it_is_saved_with_the_pages(self):
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertRegex(html, r'data-waiting-script="/static/js/waiting[^"]*\.js"')


class FormPagesTests(EntryTestCase):
    def test_every_page_that_adds_a_record_is_listed_and_none_that_needs_an_id(self):
        pages = form_pages()
        for path in (
            "/app/expenses/add/",
            "/app/sales/invoices/new/",
            "/app/customers/new/",
            "/app/catalog/products/new/",
            "/app/payments/receipts/new/",
        ):
            with self.subTest(path=path):
                self.assertIn(path, pages)
        self.assertTrue(all(entry_mode(path) == QUEUE for path in pages))
        self.assertFalse([path for path in pages if "<" in path])

    def test_signed_in_devices_can_ask_for_the_list_and_signed_out_ones_get_nothing(self):
        url = reverse("offline:session") + "?forms=1"
        self.assertIn("/app/expenses/add/", self.client.get(url).json()["form_pages"])
        self.assertNotIn("form_pages", self.client.get(reverse("offline:session")).json())
        self.client.logout()
        self.assertNotIn("form_pages", self.client.get(url).json())
