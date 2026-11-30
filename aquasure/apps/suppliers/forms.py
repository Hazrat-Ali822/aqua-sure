from apps.core.forms import MasterDataForm

from .models import Supplier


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
