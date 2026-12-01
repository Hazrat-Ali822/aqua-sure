"""Supplier payments settle the payable created by goods receipts (SRS workflow 6.1)."""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounting.models import JournalEntry
from apps.accounting.services import account_for, balance, credit, debit, post_journal, source_key
from apps.accounts.roles import ACCOUNTANT, PURCHASING_OFFICER, SALESMAN
from apps.core.tests import factories
from apps.core.tests.helpers import make_user, sync_roles
from apps.payments.models import SupplierPayment
from apps.payments.services import PaymentError, pay_supplier

D = Decimal
TODAY = timezone.localdate()


class SupplierPaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.accountant = make_user("accountant", ACCOUNTANT)
        cls.buyer = make_user("buyer", PURCHASING_OFFICER)
        cls.salesman = make_user("salesman", SALESMAN)
        cls.supplier = factories.supplier()
        cls.bank = account_for("bank")

    def owe(self, amount):
        """A payable as a goods receipt would create it."""
        post_journal(
            entry_date=TODAY,
            description="Goods received",
            lines=[
                debit(account_for("raw_material_inventory"), D(amount)),
                credit(account_for("accounts_payable"), D(amount), party=self.supplier),
            ],
            user=self.accountant,
        )

    def pay(self, amount, **kwargs):
        return pay_supplier(
            supplier=self.supplier,
            amount=D(amount),
            payment_date=kwargs.pop("payment_date", TODAY),
            paid_from=kwargs.pop("paid_from", self.bank),
            reference="CHQ-1",
            user=self.accountant,
            **kwargs,
        )

    def test_payment_reduces_the_payable(self):
        self.owe("5000")
        payment = self.pay("3000")
        self.assertEqual(payment.payment_number, "SP-000001")
        entry = JournalEntry.objects.get(posting_key=source_key(payment))
        self.assertEqual(entry.lines.get(account__code="2100").debit, D("3000"))
        self.assertEqual(entry.lines.get(account=self.bank).credit, D("3000"))
        self.assertEqual(balance("accounts_payable", party=self.supplier), D("2000"))

    def test_overpayment_leaves_an_advance(self):
        self.owe("1000")
        self.pay("1500")
        self.assertEqual(balance("accounts_payable", party=self.supplier), D("-500"))

    def test_rules(self):
        with self.assertRaisesMessage(PaymentError, "cash or bank"):
            self.pay("10", paid_from=account_for("accounts_receivable"))
        with self.assertRaisesMessage(PaymentError, "future"):
            self.pay("10", payment_date=TODAY.replace(year=TODAY.year + 1))
        with self.assertRaisesMessage(PaymentError, "more than zero"):
            self.pay("0")
        self.assertFalse(SupplierPayment.objects.exists())

    def test_resubmission_pays_once(self):
        key = uuid.uuid4()
        self.assertEqual(self.pay("100", submission_key=key).pk, self.pay("100", submission_key=key).pk)
        self.assertEqual(SupplierPayment.objects.count(), 1)

    def test_screens_and_permissions(self):
        self.owe("800")
        self.client.force_login(self.accountant)
        response = self.client.post(
            reverse("payments:supplier_payment_create"),
            {
                "supplier": self.supplier.pk,
                "payment_date": TODAY.isoformat(),
                "amount": "800",
                "paid_from": self.bank.pk,
                "reference": "TRX-9",
                "notes": "",
                "submission_key": str(uuid.uuid4()),
            },
        )
        payment = SupplierPayment.objects.get()
        self.assertRedirects(response, reverse("payments:supplier_payment_detail", args=[payment.pk]))
        self.assertContains(
            self.client.get(reverse("payments:supplier_balances")), "Nothing is owed to suppliers."
        )
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("payments:supplier_payment_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("payments:supplier_payment_create")).status_code, 403)
        self.client.force_login(self.salesman)
        self.assertEqual(self.client.get(reverse("payments:supplier_balances")).status_code, 403)
