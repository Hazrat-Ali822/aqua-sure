from django.forms import inlineformset_factory

from apps.core.forms import MasterDataForm
from apps.core.suggestions import suggest_from

from .models import Supplier, SupplierContact


class SupplierForm(MasterDataForm):
    class Meta:
        model = Supplier
        fields = [
            "supplier_code",
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "tax_number",
            "payment_terms_days",
            "active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The page offers the addresses already saved; a new or changed address can still be typed.
        suggest_from(self.fields["address"], "supplier-addresses")
        self.fields["address"].help_text = "Type it, or start typing to pick one already saved."


class ContactForm(MasterDataForm):
    class Meta:
        model = SupplierContact
        fields = ["name", "role", "phone", "email"]


ContactFormSet = inlineformset_factory(Supplier, SupplierContact, form=ContactForm, extra=1, can_delete=True)
