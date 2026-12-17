import uuid

from django import forms
from django.utils import timezone

from apps.catalog.models import ContainerType
from apps.core.forms import AccessibleErrorsMixin
from apps.customers.models import Customer

from .models import ContainerAdjustmentReason, ContainerTransactionType

DIRECTIONS = [
    (ContainerTransactionType.ADJUSTMENT_IN, "The customer holds more"),
    (ContainerTransactionType.ADJUSTMENT_OUT, "The customer holds fewer"),
]


class AdjustmentForm(AccessibleErrorsMixin, forms.Form):
    customer = forms.ModelChoiceField(queryset=Customer.objects.filter(active=True))
    container_type = forms.ModelChoiceField(queryset=ContainerType.objects.filter(active=True))
    transaction_type = forms.ChoiceField(label="Change", choices=DIRECTIONS)
    quantity = forms.IntegerField(min_value=1)
    reason = forms.ChoiceField(choices=ContainerAdjustmentReason.choices)
    transaction_date = forms.DateField(
        label="Date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    notes = forms.CharField(max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("transaction_date", timezone.localdate())

    def clean_transaction_date(self):
        value = self.cleaned_data["transaction_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The date cannot be in the future.")
        return value


class ReceiveForm(AccessibleErrorsMixin, forms.Form):
    quantity = forms.IntegerField(label="How many came back", min_value=1)
    transaction_date = forms.DateField(
        label="Date",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        initial=timezone.localdate,
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def clean_transaction_date(self):
        value = self.cleaned_data["transaction_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The date cannot be in the future.")
        return value
