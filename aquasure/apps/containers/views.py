import uuid

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.crud import Column, ListFilter, RecordListView
from apps.core.documents import next_url
from apps.core.periods import PeriodForm, period_context

from .forms import AdjustmentForm, ReceiveForm
from .models import (
    INCREASING_TYPES,
    ContainerTransaction,
    ContainerTransactionType,
    CustomerContainerBalance,
)
from .services import ContainerError, adjust_holding, pending_issues, receive_empties


def source_text(record: ContainerTransaction) -> str:
    document = record.source_document
    if record.invoice_id:
        return document.invoice_number
    if record.sales_return_id:
        return document.return_number
    if record.delivery_id:
        return document.delivery_number
    if record.against_id:
        return source_text(record.against)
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
    date_field = "transaction_date"
    back_link = (
        "Bottles with customers",
        "containers:holding_list",
        "containers.view_customercontainerbalance",
    )
    model = ContainerTransaction
    url_namespace = "containers"
    url_prefix = "transaction"
    nav_key = "container_history"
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
    select_related = (
        "customer",
        "container_type",
        "invoice",
        "sales_return",
        "delivery",
        "against__invoice",
        "against__delivery",
    )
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
        messages.success(request, f"Container adjustment {record.transaction_number} saved.")
        return HttpResponseRedirect(reverse("containers:transaction_list"))


class PendingListView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Empties still to come back, one line for each sale or delivery that gave them."""

    permission_required = "containers.view_containertransaction"
    template_name = "containers/pending_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()[:100].lower()
        everything = self.request.GET.get("show") == "all"
        start, end = PeriodForm(self.request.GET).dates()
        rows = []
        holding = {
            (balance.customer_id, balance.container_type_id): balance.quantity
            for balance in CustomerContainerBalance.objects.all()
        }
        for row in pending_issues():
            issue = row.issue
            given = issue.transaction_date
            if (start and given < start) or (end and given > end):
                continue
            if not (row.pending or everything):
                continue
            text = f"{issue.customer.name} {issue.customer.phone} {source_text(issue)}".lower()
            if query in text:
                rows.append(
                    {
                        "row": row,
                        "issue": issue,
                        "source": source_text(issue),
                        "holding": holding.get((issue.customer_id, issue.container_type_id), 0),
                        "key": uuid.uuid4(),
                    }
                )
        context.update(period_context(self.request.GET))
        context.update(
            {
                "nav_key": "empties_pending",
                "rows": rows,
                "query": self.request.GET.get("q", ""),
                "everything": everything,
                "total": sum(item["row"].pending for item in rows),
                "return_to": self.request.get_full_path(),
                "today": timezone.localdate().isoformat(),
                "may_receive": self.request.user.has_perm("containers.receive_empties"),
                "customer_count": len({item["issue"].customer_id for item in rows if item["row"].pending}),
            }
        )
        return context


class ReceiveEmptiesView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """One giving: what is still out, the form to take some back, and what has happened so far."""

    permission_required = "containers.view_containertransaction"
    template_name = "containers/receive.html"

    def load(self, pk):
        self.issue = get_object_or_404(
            ContainerTransaction.objects.select_related("customer", "container_type", "invoice", "delivery"),
            pk=pk,
            transaction_type__in=INCREASING_TYPES,
        )
        self.row = next(row for row in pending_issues(self.issue.customer) if row.issue.pk == self.issue.pk)

    def may_receive(self) -> bool:
        return self.request.user.has_perm("containers.receive_empties")

    def show(self, form, status=200):
        history = list(self.issue.returns_against.select_related("posted_by").order_by("id"))
        return self.render_to_response(
            {
                "nav_key": "empties_pending",
                "issue": self.issue,
                "row": self.row,
                "source": source_text(self.issue),
                "history": history,
                # Empties that came with a later sale or delivery, counted against the oldest giving.
                "elsewhere": self.row.returned - sum(record.quantity for record in history),
                "form": form if self.may_receive() and self.row.pending else None,
                "next_url": next_url(self.request),
            },
            status=status,
        )

    def get(self, request, pk):
        self.load(pk)
        return self.show(ReceiveForm())

    def post(self, request, pk):
        if not self.may_receive():
            raise PermissionDenied
        self.load(pk)
        form = ReceiveForm(request.POST)
        if not form.is_valid():
            return self.show(form, status=400)
        try:
            record = receive_empties(self.issue, user=request.user, request=request, **form.cleaned_data)
        except ContainerError as exc:
            form.add_error(None, str(exc))
            return self.show(form, status=400)
        noun = "bottle" if record.quantity == 1 else "bottles"
        messages.success(request, f"{record.quantity} empty {noun} received ({record.transaction_number}).")
        return HttpResponseRedirect(next_url(request) or reverse("containers:receive", args=[pk]))
