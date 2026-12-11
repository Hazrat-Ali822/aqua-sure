"""Edits kept on a device and sent later (docs/offline-design.md, phase 3b).

A phone that was offline holds a copy of the edit page. If somebody changed the record meanwhile, sending the
form would overwrite their change without a word, so the edit is refused and goes to "Needs attention".
"""

import re
import uuid
from datetime import timedelta
from unittest import mock

from django.db.models.query import QuerySet
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.core.tests.helpers import make_user, sync_roles
from apps.customers.models import Customer, CustomerAddress
from apps.customers.tests.test_customers import customer_post
from apps.expenses.models import Expense
from apps.offline.models import OfflineEntry
from apps.offline.rules import ONLINE_ONLY, QUEUE, entry_mode
from apps.offline.tests.test_entries import EntryTestCase


def saved_an_hour_ago(record):
    """Put the record's last save well in the past.

    The stamp is the time of the last save. A clock that ticks every few milliseconds (Windows) would give
    two saves in one test the same time, so a test would see no change where there was one.
    """
    type(record).objects.filter(pk=record.pk).update(updated_at=timezone.now() - timedelta(hours=1))
    return record


def stamp(record) -> str:
    """What the edit page carries for the record, as it is at this moment."""
    record.refresh_from_db()
    return record.updated_at.isoformat()


class KeptEditTests(EntryTestCase):
    def setUp(self):
        super().setUp()
        self.expense_record = saved_an_hour_ago(self.expense())
        self.edit_url = reverse("expenses:expense_update", args=[self.expense_record.pk])

    def kept(self, **changes):
        """The form as a phone sends it: the page's stamp and the values."""
        return self.data(**{"offline_basis": stamp(self.expense_record), **changes})

    def test_the_edit_page_carries_a_stamp_of_the_record_and_may_be_kept(self):
        page = self.client.get(self.edit_url)
        self.assertContains(page, 'data-offline="queue"')
        match = re.search(r'name="offline_basis" value="([^"]+)"', page.content.decode())
        self.assertTrue(match, "the edit page has no stamp")
        self.assertEqual(match.group(1), stamp(self.expense_record))

    def test_an_edit_made_from_a_current_page_is_sent_once(self):
        entry_id = uuid.uuid4()
        _, answer = self.send(self.edit_url, self.kept(description="Rent for December"), entry_id=entry_id)
        self.assertEqual(answer["status"], "sent", answer)
        self.expense_record.refresh_from_db()
        self.assertEqual(self.expense_record.description, "Rent for December")

        _, again = self.send(self.edit_url, self.kept(description="Rent for December"), entry_id=entry_id)
        self.assertEqual((again["status"], again.get("repeat")), ("sent", True))
        self.assertEqual(OfflineEntry.objects.count(), 1)

    def test_an_edit_from_a_page_saved_before_the_record_changed_is_refused(self):
        saved_page = self.kept(description="My change")
        self.client.post(self.edit_url, self.data(description="Somebody else's change"))  # online, meanwhile

        _, answer = self.send(self.edit_url, saved_page)

        self.assertEqual(answer["status"], "refused")
        self.assertIn("was changed after this page was saved", answer["reasons"][0])
        self.expense_record.refresh_from_db()
        self.assertEqual(self.expense_record.description, "Somebody else's change")
        self.assertFalse(OfflineEntry.objects.exists())

    def test_a_second_edit_made_from_the_same_saved_page_is_refused(self):
        page = self.kept(description="First")
        _, first = self.send(self.edit_url, page)
        _, second = self.send(self.edit_url, {**page, "description": "Second"})
        self.assertEqual((first["status"], second["status"]), ("sent", "refused"))
        self.expense_record.refresh_from_db()
        self.assertEqual(self.expense_record.description, "First")

    def test_a_kept_edit_with_no_stamp_is_refused(self):
        """A page saved before the stamp existed must not be taken as matching."""
        _, answer = self.send(self.edit_url, self.data(description="Old page"))
        self.assertEqual(answer["status"], "refused")
        self.expense_record.refresh_from_db()
        self.assertNotEqual(self.expense_record.description, "Old page")

    def test_a_refused_edit_can_be_sent_again_with_a_current_page(self):
        entry_id = uuid.uuid4()
        _, refused = self.send(self.edit_url, self.data(description="Late"), entry_id=entry_id)
        _, accepted = self.send(self.edit_url, self.kept(description="Late"), entry_id=entry_id)
        self.assertEqual((refused["status"], accepted["status"]), ("refused", "sent"))

    def test_an_edit_sent_the_ordinary_way_is_not_checked(self):
        response = self.client.post(self.edit_url, self.data(description="Online"))
        self.assertEqual(response.status_code, 302)
        self.expense_record.refresh_from_db()
        self.assertEqual(self.expense_record.description, "Online")

    def test_the_row_is_locked_only_inside_a_kept_entry(self):
        """Locking outside a transaction fails on PostgreSQL, so an ordinary edit must not ask for it."""
        keep_query = {"autospec": True, "side_effect": lambda qs, **kwargs: qs}

        def record_locks(lock):
            # Other code locks rows of its own, inside its own transaction; only the edit's lock counts.
            return [call for call in lock.call_args_list if call.kwargs.get("of") == ("self",)]

        with mock.patch.object(QuerySet, "select_for_update", **keep_query) as lock:
            self.client.post(self.edit_url, self.data(description="Online"))
            self.assertEqual(record_locks(lock), [])
            _, answer = self.send(self.edit_url, self.kept(description="Kept"))
            self.assertEqual(answer["status"], "sent", answer)
            self.assertEqual(len(record_locks(lock)), 1)

    def test_what_changes_who_may_edit_is_still_checked_on_arrival(self):
        approved = self.expense()
        approved.status = "approved"
        approved.approved_by = self.accountant
        approved.approved_at = approved.created_at
        approved.save()
        _, answer = self.send(
            reverse("expenses:expense_update", args=[approved.pk]),
            self.data(description="Too late", offline_basis=stamp(approved)),
        )
        self.assertEqual(answer["status"], "refused")
        self.assertIn("can no longer be edited", answer["reasons"][0])
        self.assertFalse(Expense.objects.filter(description="Too late").exists())


class EditsThatStayOnlineTests(EntryTestCase):
    def test_changes_to_the_books_and_to_how_people_are_paid_are_refused_by_the_server(self):
        for name in (
            "accounting:account_update",
            "payroll:component_update",
            "payroll:structure_update",
            "commission:plan_update",
            "commission:assignment_update",
        ):
            with self.subTest(name=name):
                self.assertEqual(entry_mode(reverse(name, args=[1])), ONLINE_ONLY)
                _, answer = self.send(reverse(name, args=[1]))
                self.assertEqual(answer["status"], "refused")
                self.assertIn("internet", answer["reasons"][0])
        self.assertFalse(OfflineEntry.objects.exists())

    def test_every_other_record_edit_may_be_kept(self):
        for name in ("customers:customer_update", "catalog:product_update", "expenses:expense_update"):
            with self.subTest(name=name):
                self.assertEqual(entry_mode(reverse(name, args=[1])), QUEUE)

    def test_actions_on_a_record_still_wait_for_the_owner_to_decide(self):
        for name in ("expenses:expense_approve", "expenses:expense_cancel"):
            with self.subTest(name=name):
                self.assertEqual(entry_mode(reverse(name, args=[1])), ONLINE_ONLY)


class RowsOfARecordTests(TestCase):
    """Rows saved with the record (addresses) must change the stamp too, or a change to them is missed."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()

    def setUp(self):
        self.client.force_login(make_user("sales", roles.SALES_OFFICER))
        self.customer = saved_an_hour_ago(Customer.objects.create(customer_code="C-100", name="Test Clinic"))
        self.address = CustomerAddress.objects.create(
            customer=self.customer, label="A", address="1 Road", is_default=True
        )
        self.url = reverse("customers:customer_update", args=[self.customer.pk])

    def rows(self, **changes):
        row = {"id": str(self.address.pk), "label": "A", "address": "1 Road", "is_default": "on", **changes}
        return customer_post([row], initial=1)

    def test_changing_only_an_address_row_changes_the_stamp(self):
        before = stamp(self.customer)
        response = self.client.post(self.url, self.rows(address="2 Road"))
        self.assertEqual(response.status_code, 302)
        self.address.refresh_from_db()
        self.assertEqual(self.address.address, "2 Road")
        self.assertNotEqual(stamp(self.customer), before)

    def test_an_edit_with_rows_is_kept_and_refused_when_the_rows_changed_meanwhile(self):
        saved_page = {**self.rows(label="Mine"), "offline_basis": stamp(self.customer)}
        self.client.post(self.url, self.rows(label="Theirs"))  # somebody else, online
        response = self.client.post(self.url, saved_page, headers={"X-Offline-Entry-Id": str(uuid.uuid4())})
        self.assertEqual(response.json()["status"], "refused")
        self.address.refresh_from_db()
        self.assertEqual(self.address.label, "Theirs")
