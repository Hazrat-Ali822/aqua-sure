from django.db.models import Q

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
)
from apps.core.suggestions import most_used, standard_and_used

from .forms import AddressFormSet, CustomerForm
from .models import CUSTOMER_TYPES, Customer, CustomerAddress


class CustomerViewMixin:
    model = Customer
    form_class = CustomerForm
    url_namespace = "customers"
    url_prefix = "customer"
    nav_key = "customers"
    formset_class = AddressFormSet
    formset_title = "Delivery addresses"
    formset_item_name = "address"
    add_links = {"assigned_salesman": ("employees:employee_create", "Add a new employee")}

    def suggestions(self):
        addresses = CustomerAddress.objects.all()
        return {
            **super().suggestions(),
            "address-lines": most_used(addresses, "address"),
            "address-areas": most_used(addresses, "area"),
            "address-cities": most_used(addresses, "city"),
        }


class CustomerListView(CustomerViewMixin, RecordListView):
    columns = (
        Column("Code", "customer_code"),
        Column("Name", "name"),
        Column("Type", "customer_type"),
        Column("Phone", "phone"),
        Column("Credit limit", "credit_limit", money),
        Column("Terms (days)", "payment_terms_days"),
        Column("Salesman", "assigned_salesman"),
        Column("Active", "active"),
    )
    search_fields = (
        "customer_code",
        "name",
        "phone",
        "addresses__address",
        "addresses__area",
        "addresses__city",
    )
    select_related = ("assigned_salesman",)

    @property
    def filters(self):
        # The types in use, and the usual ones, so a type typed on a customer can be filtered on.
        types = standard_and_used(CUSTOMER_TYPES, Customer.objects.all(), "customer_type")
        return (
            ACTIVE_FILTER,
            ListFilter(
                name="type",
                label="Customer type",
                options=(("", "All types"), *((name, name) for name in types)),
                lookups={name: Q(customer_type=name) for name in types},
            ),
        )

    def get_queryset(self):
        # Searching by address can match several addresses of one customer.
        return super().get_queryset().distinct()


class CustomerCreateView(CustomerViewMixin, RecordCreateView):
    pass


class CustomerUpdateView(CustomerViewMixin, RecordUpdateView):
    pass
