"""Empties received against one giving, and what is still out on each."""

import uuid

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.containers.models import ContainerAdjustmentReason, ContainerTransactionType
from apps.containers.services import (
    ContainerEntry,
    ContainerError,
    customer_holding,
    pending_issues,
    post_container_transactions,
    receive_empties,
)
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles

TODAY = timezone.localdate()


class PendingBottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.accountant = make_user("accountant", roles.ACCOUNTANT)
        cls.customer = factories.customer()
        cls.bottles = factories.container_type()

    def post(self, transaction_type, quantity, **extra):
        (record,) = post_container_transactions(
            customer=self.customer,
            entries=[ContainerEntry(self.bottles, transaction_type, quantity)],
            transaction_date=TODAY,
            user=self.owner,
            **extra,
        )
        return record

    def receive(self, issue, quantity, key=None):
        return receive_empties(
            issue,
            quantity=quantity,
            transaction_date=TODAY,
            user=self.owner,
            submission_key=key or uuid.uuid4(),
        )

    def pending(self):
        return [row.pending for row in pending_issues(self.customer)]

    def test_returns_count_on_the_chosen_giving_and_the_others_on_the_oldest(self):
        opening = self.post(
            ContainerTransactionType.ADJUSTMENT_IN, 3, reason=ContainerAdjustmentReason.OPENING
        )
        self.post(ContainerTransactionType.ISSUE, 20)
        second = self.post(ContainerTransactionType.ISSUE, 10)

        self.receive(second, 4)
        self.assertEqual(self.pending(), [3, 20, 6])
        self.post(ContainerTransactionType.RETURN, 5)  # taken at a sale: no giving named
        self.assertEqual(self.pending(), [0, 18, 6])
        self.post(ContainerTransactionType.ADJUSTMENT_OUT, 1, reason=ContainerAdjustmentReason.LOST)
        self.assertEqual(self.pending(), [0, 17, 6])
        self.assertEqual(sum(self.pending()), customer_holding(self.customer, self.bottles))
        self.assertEqual(opening.returns_against.count(), 0)

    def test_no_more_than_is_still_out_and_a_repeat_saves_once(self):
        issue = self.post(ContainerTransactionType.ISSUE, 5)
        self.post(ContainerTransactionType.ISSUE, 5)
        with self.assertRaisesMessage(ContainerError, "Only 5"):
            self.receive(issue, 6)
        key = uuid.uuid4()
        self.assertEqual(self.receive(issue, 2, key), self.receive(issue, 2, key))
        self.assertEqual(self.pending(), [3, 5])

    def test_the_screens_receive_and_keep_the_history(self):
        issue = self.post(ContainerTransactionType.ISSUE, 5)
        url = reverse("containers:receive", args=[issue.pk])
        self.client.force_login(self.owner)
        pending_page = self.client.get(reverse("containers:pending_list"))
        self.assertContains(pending_page, url)
        self.assertContains(pending_page, "Still out: 5 with 1 customer(s).")
        self.assertContains(pending_page, "Customer holds in all")
        data = {"quantity": "2", "transaction_date": TODAY.isoformat(), "submission_key": str(uuid.uuid4())}
        self.assertRedirects(self.client.post(url, data), url)
        self.assertContains(self.client.get(url), "2 came back")
        self.assertContains(self.client.get(url), "Still out: <strong>3</strong> of 5")

    def test_empties_are_received_from_the_list_itself(self):
        issue = self.post(ContainerTransactionType.ISSUE, 5)
        url = reverse("containers:receive", args=[issue.pk])
        listing = reverse("containers:pending_list")
        self.client.force_login(self.owner)
        page = self.client.get(listing)
        self.assertContains(page, 'name="quantity"')
        data = {
            "quantity": "5",
            "transaction_date": TODAY.isoformat(),
            "submission_key": str(page.context["rows"][0]["key"]),
            "next": listing,
        }
        self.assertRedirects(self.client.post(url, data), listing)
        self.assertEqual(self.pending(), [0])
        self.assertNotContains(self.client.get(listing), 'name="quantity"')

    def test_someone_who_may_only_look_gets_no_receive_box_on_the_list(self):
        self.post(ContainerTransactionType.ISSUE, 5)
        self.client.force_login(self.accountant)
        self.assertNotContains(self.client.get(reverse("containers:pending_list")), 'name="quantity"')

    def test_someone_who_may_only_look_cannot_receive(self):
        issue = self.post(ContainerTransactionType.ISSUE, 5)
        url = reverse("containers:receive", args=[issue.pk])
        self.client.force_login(self.accountant)
        self.assertNotContains(self.client.get(url), 'name="quantity"')
        self.assertEqual(self.client.post(url, {"quantity": "1"}).status_code, 403)
