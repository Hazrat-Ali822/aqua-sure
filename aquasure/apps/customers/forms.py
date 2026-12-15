from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.core.forms import MasterDataForm, OpenListMixin
from apps.core.suggestions import suggest_from
from apps.employees.models import WORKING_STATUSES

from .models import CUSTOMER_TYPES, Customer, CustomerAddress

SUGGESTION_HELP = "Type it, or start typing to pick one already saved."


class CustomerForm(OpenListMixin, MasterDataForm):
    open_lists = {"customer_type": ("customer-types", CUSTOMER_TYPES)}

    class Meta:
        model = Customer
        fields = [
            "customer_code",
            "name",
            "customer_type",
            "price_type",
            "phone",
            "email",
            "credit_limit",
            "payment_terms_days",
            "assigned_salesman",
            "active",
        ]
        labels = {"credit_limit": "Credit limit (PKR)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_choices("assigned_salesman", Q(employment_status__in=WORKING_STATUSES))


class AddressForm(MasterDataForm):
    class Meta:
        model = CustomerAddress
        fields = ["label", "address", "area", "city", "is_default"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The page offers the addresses, areas and cities already saved; a new one can still be typed.
        suggest_from(self.fields["address"], "address-lines")
        suggest_from(self.fields["area"], "address-areas")
        suggest_from(self.fields["city"], "address-cities")
        self.fields["address"].help_text = SUGGESTION_HELP


class BaseAddressFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        defaults = sum(
            1
            for form in self.forms
            if form.cleaned_data.get("is_default") and (form.instance.pk or form.has_changed())
        )
        if defaults > 1:
            raise forms.ValidationError("Mark only one address as the default delivery address.")

    def save(self, commit=True):
        # Save addresses losing the default flag before the one gaining it, so the
        # one-default-per-customer constraint is never violated mid-save.
        instances = super().save(commit=False)
        if commit:
            for instance in sorted(instances, key=lambda address: address.is_default):
                instance.save()
        return instances


AddressFormSet = inlineformset_factory(
    Customer, CustomerAddress, form=AddressForm, formset=BaseAddressFormSet, extra=1, can_delete=False
)
