import uuid
from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.accounting.models import Account
from apps.core.crud import money
from apps.core.documents import Table, table_row
from apps.core.formats import show_date
from apps.core.forms import AccessibleErrorsMixin
from apps.customers.models import Customer
from apps.suppliers.models import Supplier

from .models import PaymentMethod

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class CustomerChoiceForm(AccessibleErrorsMixin, forms.Form):
    customer = forms.ModelChoiceField(queryset=Customer.objects.filter(active=True))


class AllocationFieldsMixin:
    """One "apply" amount per open invoice of the customer."""

    def add_allocation_fields(self, invoices):
        self.invoices = invoices
        for invoice in invoices:
            self.fields[f"apply_{invoice.pk}"] = forms.DecimalField(
                label=f"Put towards bill {invoice.invoice_number}",
                max_digits=14,
                decimal_places=2,
                min_value=Decimal("0"),
                required=False,
            )

    def allocations(self):
        return [
            (invoice, self.cleaned_data[f"apply_{invoice.pk}"])
            for invoice in self.invoices
            if self.cleaned_data.get(f"apply_{invoice.pk}")
        ]

    def check_allocations(self, available: Decimal) -> None:
        total = Decimal("0")
        for invoice in self.invoices:
            amount = self.cleaned_data.get(f"apply_{invoice.pk}") or Decimal("0")
            if amount > invoice.balance_due:
                self.add_error(f"apply_{invoice.pk}", f"Only {money(invoice.balance_due)} is outstanding.")
            total += amount
        if total > available:
            raise forms.ValidationError(
                f"The amounts applied add up to {money(total)}, more than {money(available)}."
            )

    def allocation_table(self, hint: str) -> Table:
        rows = [
            table_row(
                invoice.invoice_number,
                [
                    show_date(invoice.invoice_date),
                    show_date(invoice.due_date),
                    money(invoice.total),
                    money(invoice.balance_due),
                ],
                [self[f"apply_{invoice.pk}"]],
            )
            for invoice in self.invoices
        ]
        return Table(
            "Put towards open bills",
            ["Bill", "Date", "Due", "Total", "Balance", "Put towards (PKR)"],
            rows,
            empty="This customer has no open bills.",
            hint=hint,
        )


class PaymentForm(AllocationFieldsMixin, AccessibleErrorsMixin, forms.Form):
    payment_date = forms.DateField(widget=DATE_INPUT)
    amount = forms.DecimalField(
        label="Amount (PKR)", max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    method = forms.ChoiceField(label="Paid by", choices=PaymentMethod.choices, initial=PaymentMethod.CASH)
    reference = forms.CharField(label="Cheque or transaction ID", max_length=60, required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, invoices, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_allocation_fields(invoices)
        self.initial.setdefault("payment_date", timezone.localdate())

    def clean_payment_date(self):
        value = self.cleaned_data["payment_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The payment date cannot be in the future.")
        return value

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("method") not in (None, PaymentMethod.CASH)
            and not cleaned.get("reference", "").strip()
        ):
            self.add_error("reference", "Enter the cheque number or transaction ID for a non-cash payment.")
        if cleaned.get("amount"):
            self.check_allocations(cleaned["amount"])
        return cleaned

    def header_fields(self):
        return [self["payment_date"], self["amount"], self["method"], self["reference"], self["notes"]]

    def tables(self):
        return [
            self.allocation_table(
                "Leave a bill empty to skip it. Anything not applied stays as customer credit."
            )
        ]


class ApplyCreditForm(AllocationFieldsMixin, AccessibleErrorsMixin, forms.Form):
    expected_allocated = forms.DecimalField(widget=forms.HiddenInput, max_digits=14, decimal_places=2)

    def __init__(self, *args, invoices, available, **kwargs):
        super().__init__(*args, **kwargs)
        self.available = available
        self.add_allocation_fields(invoices)

    def clean(self):
        cleaned = super().clean()
        self.check_allocations(self.available)
        if not self.allocations() and not self.errors:
            raise forms.ValidationError("Enter an amount for at least one invoice.")
        return cleaned

    def header_fields(self):
        return []

    def tables(self):
        return [self.allocation_table("Leave a bill empty to skip it.")]


class SupplierPaymentForm(AccessibleErrorsMixin, forms.Form):
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.filter(active=True).order_by("name"))
    payment_date = forms.DateField(widget=DATE_INPUT)
    amount = forms.DecimalField(
        label="Amount (PKR)", max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    paid_from = forms.ModelChoiceField(
        label="Paid from",
        queryset=Account.objects.filter(is_cash=True, active=True).order_by("code"),
        help_text="The cash or bank account the money leaves.",
    )
    reference = forms.CharField(label="Cheque or transaction ID", max_length=60, required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("payment_date", timezone.localdate())

    def clean_payment_date(self):
        value = self.cleaned_data["payment_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The payment date cannot be in the future.")
        return value

    def header_fields(self):
        return [
            self["supplier"],
            self["payment_date"],
            self["amount"],
            self["paid_from"],
            self["reference"],
            self["notes"],
        ]

    def tables(self):
        return []
