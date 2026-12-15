from apps.core.crud import ACTIVE_FILTER, Column, RecordCreateView, RecordListView, RecordUpdateView
from apps.core.suggestions import most_used

from .forms import SupplierForm
from .models import Supplier


class SupplierViewMixin:
    model = Supplier
    form_class = SupplierForm
    url_namespace = "suppliers"
    url_prefix = "supplier"
    nav_key = "suppliers"

    def suggestions(self):
        return {"supplier-addresses": most_used(Supplier.objects.all(), "address")}


class SupplierListView(SupplierViewMixin, RecordListView):
    columns = (
        Column("Code", "supplier_code"),
        Column("Name", "name"),
        Column("Contact person", "contact_person"),
        Column("Phone", "phone"),
        Column("Terms (days)", "payment_terms_days"),
        Column("Active", "active"),
    )
    search_fields = ("supplier_code", "name", "contact_person", "phone", "address", "tax_number")
    filters = (ACTIVE_FILTER,)


class SupplierCreateView(SupplierViewMixin, RecordCreateView):
    pass


class SupplierUpdateView(SupplierViewMixin, RecordUpdateView):
    pass
