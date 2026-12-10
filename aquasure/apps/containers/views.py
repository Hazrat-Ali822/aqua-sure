from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView

from apps.core.crud import Column, ListFilter, RecordListView

from .forms import AdjustmentForm
from .models import ContainerTransaction, ContainerTransactionType, CustomerContainerBalance
from .services import ContainerError, adjust_holding


def source_text(record: ContainerTransaction) -> str:
    document = record.source_document
    if record.invoice_id:
        return document.invoice_number
    if record.sales_return_id:
        return document.return_number
    if record.delivery_id:
        return document.delivery_number
    return record.get_reason_display()


class HoldingListView(RecordListView):
    model = CustomerContainerBalance
    url_namespace = "containers"
    url_prefix = "holding"
    nav_key = "containers"
    title = "Bottles with customers"
    description = "Returnable bottles each customer has with them, counted apart from water stock."
    create_allowed = False
    columns = (
        Column("Customer", "customer"),
        Column("Container", "container_type.name"),
        Column("Holding", "quantity"),
    )
    search_fields = ("customer__name", "customer__customer_code", "container_type__name")
    select_related = ("customer", "container_type")
    related_links = (
        ("Bottles in and out", "containers:transaction_list", "containers.view_containertransaction"),
        ("New bottle correction", "containers:adjustment_create", "containers.add_containertransaction"),
    )
    filters = (
        ListFilter(
            name="show",
            label="Show",
            options=(("held", "Holding containers"), ("all", "All")),
            lookups={"held": Q(quantity__gt=0)},
            default="held",
        ),
    )


class TransactionListView(RecordListView):
    back_link = (
        "Bottles with customers",
        "containers:holding_list",
        "containers.view_customercontainerbalance",
    )
    model = ContainerTransaction
    url_namespace = "containers"
    url_prefix = "transaction"
    nav_key = "containers"
    title = "Bottles in and out"
    create_allowed = False
    columns = (
        Column("Number", "transaction_number"),
        Column("Date", "transaction_date"),
        Column("Customer", "customer.name"),
        Column("Container", "container_type.name"),
        Column("Type", "get_transaction_type_display"),
        Column("Change", "change"),
        Column("Holding after", "balance_after"),
        Column("Source", source_text),
    )
    search_fields = ("transaction_number", "customer__name", "customer__customer_code")
    select_related = ("customer", "container_type", "invoice", "sales_return", "delivery")
    filters = (
        ListFilter(
            name="type",
            label="Type",
            options=(("", "All"), *ContainerTransactionType.choices),
            lookups={value: Q(transaction_type=value) for value in ContainerTransactionType.values},
        ),
    )


class AdjustmentCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "containers.add_containertransaction"
    template_name = "masterdata/form.html"

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "containers",
                "heading": "Container adjustment",
                "list_url": reverse("containers:holding_list"),
                "verbose_name_plural": "containers with customers",
                "form_note": "Use this for a customer's opening balance and for authorised corrections. "
                "Deliveries, empties and returns update holdings automatically.",
            },
            status=status,
        )

    def get(self, request):
        return self.render_form(AdjustmentForm())

    def post(self, request):
        form = AdjustmentForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            record = adjust_holding(user=request.user, request=request, **form.cleaned_data)
        except ContainerError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Container adjustment {record.transaction_number} posted.")
        return HttpResponseRedirect(reverse("containers:transaction_list"))
