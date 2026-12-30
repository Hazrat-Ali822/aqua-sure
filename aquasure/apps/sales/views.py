from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.catalog.models import PriceType, ProductPrice
from apps.containers.forms import ReceiveForm
from apps.containers.models import ContainerTransactionType
from apps.containers.services import pending_issues
from apps.core.crud import (
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
    quantity,
)
from apps.core.documents import (
    STEP_DONE,
    STEP_LATER,
    STEP_NOW,
    Action,
    DocumentActionView,
    DocumentDetailView,
    InlineForm,
    Section,
    Step,
    link,
)
from apps.core.formats import show_date, show_datetime
from apps.core.printing import PrintDocumentView, PrintTable
from apps.core.suggestions import most_used
from apps.customers.models import Customer, CustomerAddress
from apps.customers.services import named_buyer
from apps.payments.forms import PaymentForm
from apps.payments.services import PaymentInput

from .forms import CounterSaleForm, OrderItemFormSet, ReturnForm, SaleLineFormSet, SalesOrderForm
from .models import OPEN_ORDER_STATUSES, OrderStatus, SalesInvoice, SalesOrder, SalesReturn
from .services import (
    InvoiceLine,
    ReturnLine,
    SalesError,
    assign_order_number,
    cancel_order,
    confirm_order,
    post_counter_sale,
    post_return,
    price_for,
    price_order_items,
    returned_so_far,
)

ORDER_TONES = {
    OrderStatus.DRAFT: "muted",
    OrderStatus.CONFIRMED: "ok",
    OrderStatus.PARTIALLY_DELIVERED: "warn",
    OrderStatus.DELIVERED: "ok",
    OrderStatus.CANCELLED: "danger",
}


def date_text(value) -> str:
    return show_date(value) if value else ""


def when(value) -> str:
    return show_datetime(value) if value else ""


# ---- Start selling --------------------------------------------------------------------------------

# (label, url name, permission, icon, hint)
SELL_CHOICES = (
    ("Sell now", "sales:invoice_create", "sales.add_salesinvoice", "tag", "A customer is buying here."),
    ("Book an order", "sales:order_create", "sales.add_salesorder", "clipboard", "Deliver it later."),
    (
        "Today's route",
        "route_sales:load_list",
        "route_sales.view_salesmanload",
        "truck",
        "Salesman loads and deliveries.",
    ),
)


class SalesHomeView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Three big buttons for the three ways of selling."""

    permission_required = "sales.add_salesinvoice"
    template_name = "sales/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["nav_key"] = "sales_home"
        context["choices"] = [
            (label, url_name, icon, hint)
            for label, url_name, permission, icon, hint in SELL_CHOICES
            if self.request.user.has_perm(permission)
        ]
        return context


# ---- Orders ---------------------------------------------------------------------------------------


class OrderViewMixin:
    model = SalesOrder
    form_class = SalesOrderForm
    url_namespace = "sales"
    url_prefix = "order"
    nav_key = "sales_orders"
    add_links = {"customer": ("customers:customer_create", "Add a new customer")}

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["can_add_address"] = self.request.user.has_perm("customers.add_customeraddress")
        return kwargs

    def suggestions(self):
        return {**super().suggestions(), "address-lines": most_used(CustomerAddress.objects.all(), "address")}


class OrderListView(OrderViewMixin, RecordListView):
    date_field = "order_date"
    title = "Customer orders"
    add_label = "New customer order"
    description = "Orders booked in advance. A confirmed order is delivered by putting it on a salesman load."
    row_opens_detail = True
    columns = (
        Column("Number", "order_number"),
        Column("Customer", "customer.name"),
        Column("Order date", "order_date"),
        Column("Status", "get_status_display"),
        Column("Total", "total", money),
    )
    search_fields = ("order_number", "customer__name", "customer__customer_code")
    select_related = ("customer",)
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("open", "Open"), *OrderStatus.choices, ("all", "All")),
            lookups={
                "open": Q(status__in=[OrderStatus.DRAFT, *OPEN_ORDER_STATUSES]),
                **{value: Q(status=value) for value in OrderStatus.values},
            },
            default="open",
        ),
    )


class OrderFormMixin(OrderViewMixin):
    formset_class = OrderItemFormSet
    formset_title = "Items"
    formset_item_name = "item"
    formset_hint = (
        "Prices come from the customer's price list on the order date. Tick Delete to remove a line."
    )
    success_to_detail = True

    def save_all(self, form, formset):
        customer, order_date = form.cleaned_data["customer"], form.cleaned_data["order_date"]
        for subform in formset.kept_forms():
            variant = subform.cleaned_data.get("product_variant")
            if variant is None:
                continue
            try:
                price_for(customer, variant, order_date)
            except SalesError as exc:
                form.add_error(None, str(exc))
                return self.render_invalid(form, formset)
        return super().save_all(form, formset)

    def after_save(self, formset):
        price_order_items(self.object)


class OrderCreateView(OrderFormMixin, RecordCreateView):
    def prepare_instance(self, instance):
        assign_order_number(instance)
        instance.created_by = self.request.user

    def after_save(self, formset):
        super().after_save(formset)
        # A new order is confirmed as it is saved, so nobody has to open it and press Confirm.
        # Someone who may add orders but not change them leaves it as a draft for a person who may.
        if self.request.user.has_perm("sales.change_salesorder"):
            confirm_order(self.object, user=self.request.user, request=self.request)


class OrderUpdateView(OrderFormMixin, RecordUpdateView):
    def can_edit(self, obj):
        return obj.is_editable


class OrderDetailView(DocumentDetailView):
    model = SalesOrder
    nav_key = "sales_orders"
    list_url_name = "sales:order_list"

    def status(self):
        return self.object.get_status_display(), ORDER_TONES[self.object.status]

    def flow_steps(self):
        order = self.object
        if order.status == OrderStatus.CANCELLED:
            return []
        confirmed = order.status != OrderStatus.DRAFT
        delivered = order.status == OrderStatus.DELIVERED
        invoices = list(order.invoices.all())
        paid = delivered and bool(invoices) and all(invoice.balance_due <= 0 for invoice in invoices)
        states = [
            STEP_DONE,
            STEP_DONE if confirmed else STEP_NOW,
            STEP_DONE if delivered else (STEP_NOW if confirmed else STEP_LATER),
            STEP_DONE if paid else (STEP_NOW if delivered else STEP_LATER),
        ]
        labels = ("Write the order", "Confirm", "Deliver", "Money received")
        return [Step(label, state) for label, state in zip(labels, states, strict=True)]

    def next_step(self):
        order = self.object
        if order.status == OrderStatus.DRAFT:
            return "Check the items, then press Confirm order."
        if order.is_open:
            return "Press Put on a load so a salesman delivers it. The sale is saved on delivery."
        if order.status == OrderStatus.DELIVERED:
            owing = sum((invoice.balance_due for invoice in order.invoices.all()), 0)
            if owing > 0:
                return (
                    f"The customer still owes {money(owing)}. Open the sale and fill in its "
                    "Money received form."
                )
            return "Delivered and paid."
        return ""

    def document_fields(self):
        order = self.object
        return [
            ("Customer", str(order.customer)),
            ("Salesman", str(order.salesman) if order.salesman else ""),
            ("Order date", date_text(order.order_date)),
            ("Deliver to", str(order.delivery_address) if order.delivery_address else ""),
            ("Total", money(order.total)),
            ("Created by", str(order.created_by)),
            (
                "Confirmed",
                f"{order.confirmed_by} on {when(order.confirmed_at)}" if order.confirmed_by else "",
            ),
            ("Notes", order.notes),
        ]

    def document_sections(self):
        order = self.object
        items = [
            [
                str(item.product_variant),
                quantity(item.quantity),
                quantity(item.delivered_qty),
                quantity(item.outstanding_qty),
                money(item.unit_price),
                money(item.line_total),
            ]
            for item in order.items.select_related(
                "product_variant__product", "product_variant__capacity_unit"
            )
        ]
        drops = [
            [
                link(drop.delivery_number, reverse("route_sales:drop_detail", args=[drop.pk])),
                drop.load.load_number,
                drop.get_status_display(),
                when(drop.delivered_at),
            ]
            for drop in order.deliveries.select_related("load")
        ]
        invoices = [
            [
                link(invoice.invoice_number, reverse("sales:invoice_detail", args=[invoice.pk])),
                date_text(invoice.invoice_date),
                money(invoice.total),
                invoice.payment_status,
            ]
            for invoice in order.invoices.all()
        ]
        return [
            Section(
                "Items",
                ["Product", "Ordered", "Delivered", "Outstanding", "Unit price", "Line total"],
                items,
                footer=["Total", "", "", "", "", money(order.total)],
                numeric_from=1,
            ),
            Section(
                "Deliveries",
                ["Delivery", "Load", "Status", "Delivered at"],
                drops,
                empty="Not on any load yet.",
            ),
            Section("Sales", ["Sale", "Date", "Total", "Payment"], invoices, empty="Nothing sold yet."),
        ]

    def document_actions(self):
        order, user, actions = self.object, self.request.user, []
        can_change = user.has_perm("sales.change_salesorder")
        if order.is_editable and can_change:
            actions.append(
                Action("Edit", reverse("sales:order_update", args=[order.pk]), method="get", style="outline")
            )
        if order.status == OrderStatus.DRAFT and can_change:
            actions.append(Action("Confirm order", reverse("sales:order_confirm", args=[order.pk])))
        if (
            order.is_open
            and user.has_perm("route_sales.change_salesmanload")
            and not order.deliveries.filter(status="planned").exists()
        ):
            actions.append(
                Action(
                    "Put on a load", reverse("route_sales:order_put_on_load", args=[order.pk]), method="get"
                )
            )
        if order.status in (OrderStatus.DRAFT, OrderStatus.CONFIRMED) and can_change:
            actions.append(
                Action(
                    "Cancel order",
                    reverse("sales:order_cancel", args=[order.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for cancelling",
                )
            )
        return actions


class ConfirmOrderView(DocumentActionView):
    model = SalesOrder
    permission_required = "sales.change_salesorder"
    errors = (SalesError,)
    success_message = "Order {document.order_number} confirmed."
    detail_url_name = "sales:order_detail"

    def perform(self, document, reason):
        return confirm_order(document, user=self.request.user, request=self.request)


class CancelOrderView(DocumentActionView):
    model = SalesOrder
    permission_required = "sales.change_salesorder"
    errors = (SalesError,)
    success_message = "Order {document.order_number} cancelled."
    detail_url_name = "sales:order_detail"

    def perform(self, document, reason):
        return cancel_order(document, user=self.request.user, reason=reason, request=self.request)


# ---- Invoices -------------------------------------------------------------------------------------


class InvoiceListView(RecordListView):
    date_field = "invoice_date"
    model = SalesInvoice
    url_namespace = "sales"
    url_prefix = "invoice"
    nav_key = "invoices"
    title = "Sales"
    description = "Sales at the counter and by salesmen on their routes."
    row_opens_detail = True
    add_label = "New sale"
    columns = (
        Column("Sale", "invoice_number"),
        Column("Date", "invoice_date"),
        Column("Customer", "customer.name"),
        Column("Total", "total", money),
        Column("Balance", "balance_due", money),
        Column("Payment", "payment_status"),
    )
    search_fields = ("invoice_number", "customer__name", "customer__customer_code")
    select_related = ("customer",)
    filters = (
        ListFilter(
            name="payment",
            label="Payment",
            options=(("", "All"), ("unpaid", "Not fully paid"), ("paid", "Paid")),
            lookups={"unpaid": Q(settled_amount__lt=F("total")), "paid": Q(settled_amount__gte=F("total"))},
        ),
    )


def sale_price_table() -> dict:
    """Today's prices, so the New sale form can show each line's price and the total as you type.

    The saved sale still takes its prices from ``price_for`` on the sale date; this is only a guide.
    """
    today = timezone.localdate()
    in_effect = ProductPrice.objects.filter(effective_from__lte=today).filter(
        Q(effective_to__isnull=True) | Q(effective_to__gte=today)
    )
    general: dict[str, dict[str, str]] = {}
    special: dict[str, dict[str, str]] = {}
    for price in in_effect:
        variant, amount = str(price.product_variant_id), str(price.unit_price)
        if price.price_type == PriceType.CUSTOMER and price.customer_id:
            special.setdefault(str(price.customer_id), {})[variant] = amount
        elif price.customer_id is None:
            general.setdefault(price.price_type, {})[variant] = amount
    customers = {
        str(pk): kind for pk, kind in Customer.objects.filter(active=True).values_list("pk", "price_type")
    }
    credit = [str(pk) for pk in Customer.objects.filter(credit_limit__gt=0).values_list("pk", flat=True)]
    return {"customers": customers, "general": general, "special": special, "credit": credit}


class CounterSaleView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "sales.add_salesinvoice"
    template_name = "sales/sale_form.html"

    def forms(self):
        data = self.request.POST if self.request.method == "POST" else None
        formset = SaleLineFormSet(data, prefix="items")
        formset.extra = 1  # one row to start with; "Add another item" gives more
        return CounterSaleForm(data), formset

    def render_forms(self, form, formset, status=200):
        return self.render_to_response(
            {
                "form": form,
                "formset": formset,
                "formset_item_name": "item",
                "price_table": sale_price_table(),
                "nav_key": "sales_home",
                "heading": "New sale",
                "list_url": reverse("sales:invoice_list"),
            },
            status=status,
        )

    def get(self, request):
        return self.render_forms(*self.forms())

    def post(self, request):
        form, formset = self.forms()
        if not (form.is_valid() and formset.is_valid()):
            return self.render_forms(form, formset, status=400)
        data = form.cleaned_data
        amount, full = data["amount_received"], data["pay"] == "full"
        try:
            # A walk-in's new customer is saved only if the sale is.
            with transaction.atomic():
                customer = data["customer"]
                if data["new_name"]:
                    customer = named_buyer(
                        name=data["new_name"], phone=data["new_phone"], user=request.user, request=request
                    )
                invoice = post_counter_sale(
                    customer=customer,
                    warehouse=data["warehouse"],
                    lines=[InvoiceLine(variant, qty) for variant, qty in formset.lines()],
                    invoice_date=data["invoice_date"],
                    user=request.user,
                    payment=PaymentInput(amount, data["method"], data["reference"])
                    if amount or full
                    else None,
                    pay_in_full=full,
                    empties=form.empties(),
                    submission_key=data["submission_key"],
                    notes=data["notes"],
                    request=request,
                )
        except SalesError as exc:
            form.add_error(None, str(exc))
            return self.render_forms(form, formset, status=400)
        messages.success(request, f"Sale saved ({invoice.invoice_number}).")
        return HttpResponseRedirect(reverse("sales:invoice_detail", args=[invoice.pk]))


class InvoiceDetailView(DocumentDetailView):
    model = SalesInvoice
    nav_key = "invoices"
    list_url_name = "sales:invoice_list"
    list_label = "Sales"

    def status(self):
        invoice = self.object
        if invoice.is_overdue():
            return "Overdue", "danger"
        tone = {"Paid": "ok", "Partly paid": "warn", "Unpaid": "muted"}[invoice.payment_status]
        return invoice.payment_status, tone

    def empties_still_out(self):
        """Empty bottles still to come back from this sale, or None when none were given or not allowed."""
        invoice = self.object
        if not self.request.user.has_perm("containers.receive_empties"):
            return None
        given = invoice.container_transactions.filter(transaction_type=ContainerTransactionType.ISSUE).first()
        drop = getattr(invoice, "drop", None)
        if given is None and drop is not None:
            given = drop.container_transactions.filter(
                transaction_type=ContainerTransactionType.ISSUE
            ).first()
        if given is None:
            return None
        return sum(row.pending for row in pending_issues(invoice.customer) if row.issue.pk == given.pk)

    def flow_steps(self):
        invoice = self.object
        paid = invoice.balance_due <= 0
        steps = [Step("Sale saved", STEP_DONE), Step("Money received", STEP_DONE if paid else STEP_NOW)]
        out = self.empties_still_out()
        if out is not None:
            if out == 0:
                steps.append(Step("Empty bottles back", STEP_DONE))
            else:
                steps.append(Step("Empty bottles back", STEP_NOW if paid else STEP_LATER))
        return steps

    def next_step(self):
        invoice = self.object
        parts = []
        if invoice.balance_due > 0:
            parts.append(
                f"The customer owes {money(invoice.balance_due)} (due {date_text(invoice.due_date)}). "
                "Fill in the Money received form below."
            )
        out = self.empties_still_out()
        if out:
            parts.append(
                f"{out} empty bottle(s) are still with the customer. "
                "Fill in the Empty bottles form below when they come back."
            )
        return " ".join(parts) or "Paid in full. Nothing more to do."

    def given_empties_issue(self):
        invoice = self.object
        given = invoice.container_transactions.filter(transaction_type=ContainerTransactionType.ISSUE).first()
        drop = getattr(invoice, "drop", None)
        if given is None and drop is not None:
            given = drop.container_transactions.filter(
                transaction_type=ContainerTransactionType.ISSUE
            ).first()
        return given

    def inline_forms(self):
        """Take the money and the empty bottles on this page, not on other screens."""
        invoice, user, forms = self.object, self.request.user, []
        if invoice.balance_due > 0 and user.has_perm("payments.add_customerpayment"):
            form = PaymentForm(
                auto_id="pay_%s",
                invoices=[invoice],
                initial={"amount": invoice.balance_due, f"apply_{invoice.pk}": invoice.balance_due},
            )
            forms.append(
                InlineForm(
                    "Money received",
                    f"The customer owes {money(invoice.balance_due)} on this sale. Change the amount if "
                    "they pay only part of it.",
                    form,
                    f"{reverse('payments:payment_create')}?customer={invoice.customer_id}",
                    "documents/_inline_posting_fields.html",
                    "Save money received",
                    css_id="money-received",
                )
            )
        out = self.empties_still_out()
        given = self.given_empties_issue() if out else None
        if given is not None:
            forms.append(
                InlineForm(
                    "Empty bottles back",
                    f"{out} empty bottle(s) are still with the customer.",
                    ReceiveForm(auto_id="empties_%s", initial={"quantity": out}),
                    reverse("containers:receive", args=[given.pk]),
                    "documents/_inline_fields.html",
                    "Save",
                    css_id="empty-bottles",
                )
            )
        return forms

    def document_fields(self):
        invoice = self.object
        drop = getattr(invoice, "drop", None)
        fields = [
            ("Customer", str(invoice.customer)),
            ("Sale date", date_text(invoice.invoice_date)),
            ("Due date", date_text(invoice.due_date)),
            ("Salesman", str(invoice.salesman) if invoice.salesman else ""),
            ("Sold from godown", str(invoice.warehouse)),
            (
                "Order",
                link(invoice.order.order_number, reverse("sales:order_detail", args=[invoice.order_id]))
                if invoice.order
                else "",
            ),
            (
                "Delivery",
                link(drop.delivery_number, reverse("route_sales:drop_detail", args=[drop.pk]))
                if drop
                else "",
            ),
            ("Total", money(invoice.total)),
            ("Paid or credited", money(invoice.settled_amount)),
            ("Balance due", money(invoice.balance_due)),
            ("Saved by", f"{invoice.posted_by} on {when(invoice.posted_at)}"),
            ("Notes", invoice.notes),
        ]
        if self.request.user.has_perm("inventory.view_stockmovement"):
            # Cost is shown to the roles that already see stock costs in the movement ledger.
            fields.append(("Cost of these bottles", money(invoice.cost_total)))
        return fields

    def document_sections(self):
        invoice = self.object
        items = [
            [item.description, quantity(item.quantity), money(item.unit_price), money(item.line_total)]
            for item in invoice.items.all()
        ]
        allocations = [
            [
                link(
                    allocation.source.payment_number,
                    reverse("payments:payment_detail", args=[allocation.payment_id]),
                )
                if allocation.payment_id
                else link(
                    allocation.sales_return.return_number,
                    reverse("sales:return_detail", args=[allocation.sales_return_id]),
                ),
                "Payment" if allocation.payment_id else "Return credit",
                when(allocation.allocated_at),
                money(allocation.amount),
            ]
            for allocation in invoice.allocations.select_related("payment", "sales_return")
        ]
        returns = [
            [
                link(sales_return.return_number, reverse("sales:return_detail", args=[sales_return.pk])),
                date_text(sales_return.return_date),
                sales_return.reason,
                money(sales_return.credit_amount),
            ]
            for sales_return in invoice.returns.all()
        ]
        return [
            Section(
                "Items",
                ["Product", "Quantity", "Unit price", "Line total"],
                items,
                footer=["Total", "", "", money(invoice.total)],
                numeric_from=1,
            ),
            Section(
                "Payments and credits applied",
                ["Document", "Kind", "Applied on", "Amount"],
                allocations,
                empty="Nothing applied yet.",
                numeric_from=3,
            ),
            Section(
                "Returns",
                ["Return", "Date", "Reason", "Credit"],
                returns,
                empty="No returns.",
                numeric_from=3,
            ),
        ]

    def document_actions(self):
        invoice, user, actions = self.object, self.request.user, []
        actions.append(
            Action(
                "Print bill", reverse("sales:invoice_print", args=[invoice.pk]), method="get", style="outline"
            )
        )
        if user.has_perm("sales.add_salesreturn"):
            actions.append(
                Action(
                    "Return goods",
                    reverse("sales:return_create", args=[invoice.pk]),
                    method="get",
                    style="outline",
                )
            )
        if user.has_perm("containers.receive_empties") and not self.empties_still_out():
            given = self.given_empties_issue()
            if given is not None:
                actions.append(
                    Action(
                        "Receive empties",
                        reverse("containers:receive", args=[given.pk]),
                        method="get",
                        style="outline",
                    )
                )
        return actions


class InvoicePrintView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """A clean bill of one sale to print or save as PDF for the customer."""

    permission_required = "sales.view_salesinvoice"
    template_name = "sales/invoice_print.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        invoice = get_object_or_404(
            SalesInvoice.objects.select_related("customer", "salesman"), pk=self.kwargs["pk"]
        )
        context.update(
            {
                "invoice": invoice,
                "sale_date": show_date(invoice.invoice_date),
                "due_date": show_date(invoice.due_date),
                "items": [
                    {
                        "description": item.description,
                        "quantity": quantity(item.quantity),
                        "unit_price": money(item.unit_price),
                        "line_total": money(item.line_total),
                    }
                    for item in invoice.items.all()
                ],
                "total": money(invoice.total),
                "paid": money(invoice.settled_amount),
                "balance": money(invoice.balance_due),
                "printed_on": show_datetime(timezone.now()),
            }
        )
        return context


# ---- Returns --------------------------------------------------------------------------------------


class ReturnCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "sales.add_salesreturn"
    template_name = "documents/posting_form.html"

    def setup_invoice(self, pk):
        self.invoice = get_object_or_404(SalesInvoice.objects.select_related("customer"), pk=pk)
        previous = returned_so_far(self.invoice)
        items = list(self.invoice.items.select_related("product_variant"))
        self.eligible = {
            item.pk: item.quantity - (previous.get(item.pk, {}).get("quantity") or 0) for item in items
        }
        self.items = [item for item in items if self.eligible[item.pk] > 0]

    def make_form(self):
        data = self.request.POST if self.request.method == "POST" else None
        return ReturnForm(data, items=self.items, eligible=self.eligible)

    def render_form(self, form, status=200):
        detail_url = reverse("sales:invoice_detail", args=[self.invoice.pk])
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "invoices",
                "heading": f"Return goods: {self.invoice.invoice_number}",
                "intro": str(self.invoice.customer),
                "back_url": detail_url,
                "back_label": self.invoice.invoice_number,
                "submit_label": "Save return",
            },
            status=status,
        )

    def get(self, request, pk):
        self.setup_invoice(pk)
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.setup_invoice(pk)
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        data = form.cleaned_data
        lines = [
            ReturnLine(
                item,
                value,
                condition,
                data["good_location"] if condition == "good" else data["damaged_location"],
            )
            for item, value, condition in form.quantities()
        ]
        try:
            sales_return = post_return(
                self.invoice,
                lines=lines,
                return_date=data["return_date"],
                reason=data["reason"],
                user=request.user,
                submission_key=data["submission_key"],
                request=request,
            )
        except SalesError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Return {sales_return.return_number} saved.")
        return HttpResponseRedirect(reverse("sales:return_detail", args=[sales_return.pk]))


class ReturnListView(RecordListView):
    date_field = "return_date"
    model = SalesReturn
    url_namespace = "sales"
    url_prefix = "return"
    nav_key = "returns"
    title = "Returns"
    description = "To return goods, open the sale they were sold on."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Return", "return_number"),
        Column("Date", "return_date"),
        Column("Sale", "invoice.invoice_number"),
        Column("Customer", "customer.name"),
        Column("Credit", "credit_amount", money),
        Column("Unapplied", "unapplied_amount", money),
    )
    search_fields = ("return_number", "invoice__invoice_number", "customer__name")
    select_related = ("invoice", "customer")


class ReturnDetailView(DocumentDetailView):
    model = SalesReturn
    nav_key = "returns"
    list_url_name = "sales:return_list"

    def status(self):
        return "Saved", "ok"

    def document_fields(self):
        sales_return = self.object
        return [
            (
                "Sale",
                link(
                    sales_return.invoice.invoice_number,
                    reverse("sales:invoice_detail", args=[sales_return.invoice_id]),
                ),
            ),
            ("Customer", str(sales_return.customer)),
            ("Return date", date_text(sales_return.return_date)),
            ("Reason", sales_return.reason),
            ("Credit", money(sales_return.credit_amount)),
            ("Applied", money(sales_return.allocated_amount)),
            ("Unapplied credit", money(sales_return.unapplied_amount)),
            ("Saved by", f"{sales_return.posted_by} on {when(sales_return.posted_at)}"),
        ]

    def document_sections(self):
        rows = [
            [
                item.invoice_item.description,
                quantity(item.quantity),
                item.get_condition_display(),
                str(item.warehouse),
                money(item.credit_amount),
            ]
            for item in self.object.items.select_related("invoice_item", "warehouse")
        ]
        allocations = [
            [
                link(
                    allocation.invoice.invoice_number,
                    reverse("sales:invoice_detail", args=[allocation.invoice_id]),
                ),
                when(allocation.allocated_at),
                money(allocation.amount),
            ]
            for allocation in self.object.allocations.select_related("invoice")
        ]
        return [
            Section(
                "Items", ["Product", "Quantity", "Condition", "Returned to", "Credit"], rows, numeric_from=1
            ),
            Section(
                "Credit applied", ["Sale", "Applied on", "Amount"], allocations, empty="Not applied yet."
            ),
        ]

    def document_actions(self):
        actions = []
        if self.object.unapplied_amount > 0 and self.request.user.has_perm("payments.add_customerpayment"):
            actions.append(
                Action(
                    "Apply credit to invoices",
                    reverse("payments:return_credit_apply", args=[self.object.pk]),
                    method="get",
                )
            )
        actions.append(
            Action(
                "Print credit note",
                reverse("sales:return_print", args=[self.object.pk]),
                method="get",
                style="outline",
            )
        )
        return actions


class ReturnPrintView(PrintDocumentView):
    """The credit note a customer gets for goods handed back."""

    model = SalesReturn
    detail_url_name = "sales:return_detail"
    back_label = "Back to the return"
    heading = "Credit note"

    def get_queryset(self):
        return super().get_queryset().select_related("customer", "invoice")

    def number(self):
        return self.object.return_number

    def details(self):
        sales_return = self.object
        return [
            ("Customer", sales_return.customer.name),
            ("Phone", sales_return.customer.phone),
            ("For sale", sales_return.invoice.invoice_number),
            ("Return date", show_date(sales_return.return_date)),
            ("Reason", sales_return.reason),
        ]

    def table(self):
        rows = [
            [item.invoice_item.description, quantity(item.quantity), f"{item.credit_amount:,.2f}"]
            for item in self.object.items.select_related("invoice_item")
        ]
        return PrintTable(["Item", "Quantity", "Credit (PKR)"], rows)

    def totals(self):
        sales_return = self.object
        lines = [("Credit", sales_return.credit_amount, True)]
        if sales_return.allocated_amount > 0:
            lines.append(("Used for your bills", sales_return.allocated_amount, False))
        if sales_return.unapplied_amount > 0:
            lines.append(("Credit left on your account", sales_return.unapplied_amount, False))
        return lines

    def closing(self):
        return "This credit has been added to your account with AQUA SURE."
