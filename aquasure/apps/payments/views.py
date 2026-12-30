from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounting.models import JournalEntry, JournalLine
from apps.accounting.services import account_for, balance, source_key
from apps.containers.models import CustomerContainerBalance
from apps.core.crud import Column, ListFilter, RecordListView, back_link_context, money
from apps.core.documents import Action, DocumentDetailView, Section, link, next_url
from apps.core.formats import show_date, show_datetime
from apps.core.printing import PrintDocumentView, PrintTable, person_name
from apps.customers.models import Customer
from apps.sales.models import SalesInvoice, SalesReturn

from .forms import ApplyCreditForm, CustomerChoiceForm, PaymentForm, SupplierPaymentForm
from .models import CustomerPayment, PaymentMethod, SupplierPayment
from .services import (
    PaymentError,
    PaymentInput,
    allocate,
    customer_balance,
    oldest_first_plan,
    open_invoices,
    pay_supplier,
    record_payment,
)

AMOUNT = DecimalField(max_digits=14, decimal_places=2)
VIEW_PAYMENTS = "payments.view_customerpayment"


def date_text(value) -> str:
    return show_date(value) if value else ""


def when(value) -> str:
    return show_datetime(value) if value else ""


def _per_customer(queryset, total_field: str, applied_field: str):
    return Coalesce(
        Subquery(
            queryset.filter(customer=OuterRef("pk"))
            .order_by()
            .values("customer")
            .annotate(value=Sum(F(total_field) - F(applied_field)))
            .values("value"),
            output_field=AMOUNT,
        ),
        Value(Decimal("0")),
        output_field=AMOUNT,
    )


# ---- Payments -------------------------------------------------------------------------------------


class PaymentListView(RecordListView):
    date_field = "payment_date"
    model = CustomerPayment
    url_namespace = "payments"
    url_prefix = "payment"
    nav_key = "payments"
    title = "Money received"
    row_opens_detail = True
    add_label = "New money received"
    columns = (
        Column("Receipt", "payment_number"),
        Column("Date", "payment_date"),
        Column("Customer", "customer.name"),
        Column("Paid by", "get_method_display"),
        Column("Amount", "amount", money),
        Column("Unapplied", "unapplied_amount", money),
        Column("Collected by", "collected_by"),
    )
    search_fields = ("payment_number", "reference", "customer__name", "customer__customer_code")
    select_related = ("customer", "collected_by")
    filters = (
        ListFilter(
            name="method",
            label="Paid by",
            options=(("", "All"), *PaymentMethod.choices),
            lookups={value: Q(method=value) for value in PaymentMethod.values},
        ),
    )


class PaymentCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Choose the customer first, then enter the payment and how to apply it."""

    permission_required = "payments.add_customerpayment"
    template_name = "documents/posting_form.html"

    def customer_from(self, params):
        chooser = CustomerChoiceForm(params)
        return chooser.cleaned_data["customer"] if chooser.is_valid() else None

    def render_chooser(self):
        chooser = CustomerChoiceForm(self.request.GET or None)
        return self.response_class(
            request=self.request,
            template=["payments/choose_customer.html"],
            context={"form": chooser, "nav_key": "payments", "back_url": reverse("payments:payment_list")},
        )

    def make_form(self, customer):
        data = self.request.POST if self.request.method == "POST" else None
        invoices = list(open_invoices(customer))
        # What the customer owes on open bills is already known, so the form starts with all of it
        # filled in, oldest bill first. Change the amount to take less.
        initial = {}
        owed = sum((invoice.balance_due for invoice in invoices), Decimal("0"))
        if owed > 0:
            initial["amount"] = owed
            for invoice, amount in oldest_first_plan(customer, owed):
                initial[f"apply_{invoice.pk}"] = amount
        return PaymentForm(data, invoices=invoices, initial=initial)

    def render_form(self, form, customer, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "payments",
                "heading": f"Money received from {customer.name}",
                "intro": f"Balance now {money(customer_balance(customer))}.",
                "back_url": reverse("payments:payment_list"),
                "back_label": "Money received",
                "submit_label": "Save money received",
                "next_url": next_url(self.request),
            },
            status=status,
        )

    def get(self, request):
        customer = self.customer_from(request.GET) if "customer" in request.GET else None
        if customer is None:
            return self.render_chooser()
        return self.render_form(self.make_form(customer), customer)

    def post(self, request):
        customer = self.customer_from(request.GET)
        if customer is None:
            return self.render_chooser()
        form = self.make_form(customer)
        if not form.is_valid():
            return self.render_form(form, customer, status=400)
        data = form.cleaned_data
        try:
            payment = record_payment(
                customer=customer,
                payment=PaymentInput(data["amount"], data["method"], data["reference"]),
                payment_date=data["payment_date"],
                user=request.user,
                notes=data["notes"],
                allocations=form.allocations(),
                submission_key=data["submission_key"],
                request=request,
            )
        except PaymentError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, customer, status=400)
        messages.success(request, f"Money received and saved ({payment.payment_number}).")
        return HttpResponseRedirect(
            next_url(request) or reverse("payments:payment_detail", args=[payment.pk])
        )


class PaymentDetailView(DocumentDetailView):
    model = CustomerPayment
    nav_key = "payments"
    list_url_name = "payments:payment_list"

    def status(self):
        payment = self.object
        if payment.unapplied_amount > 0:
            return "Partly unapplied", "warn"
        return "Applied", "ok"

    def document_fields(self):
        payment = self.object
        drop = getattr(payment, "drop", None)
        return [
            (
                "Customer",
                link(str(payment.customer), reverse("payments:account_detail", args=[payment.customer_id])),
            ),
            ("Payment date", date_text(payment.payment_date)),
            ("Amount", money(payment.amount)),
            ("Paid by", payment.get_method_display()),
            ("Reference", payment.reference),
            ("Collected by", str(payment.collected_by) if payment.collected_by else ""),
            (
                "Delivery",
                link(drop.delivery_number, reverse("route_sales:drop_detail", args=[drop.pk]))
                if drop
                else "",
            ),
            ("Applied", money(payment.allocated_amount)),
            ("Unapplied", money(payment.unapplied_amount)),
            ("Recorded by", f"{payment.received_by} on {when(payment.posted_at)}"),
            ("Notes", payment.notes),
        ]

    def document_sections(self):
        rows = [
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
                "Applied to",
                ["Sale", "Applied on", "Amount"],
                rows,
                empty="Not applied yet.",
                numeric_from=2,
            )
        ]

    def document_actions(self):
        actions = []
        if self.object.unapplied_amount > 0 and self.request.user.has_perm("payments.add_customerpayment"):
            actions.append(
                Action(
                    "Apply to invoices",
                    reverse("payments:payment_apply", args=[self.object.pk]),
                    method="get",
                )
            )
        actions.append(
            Action(
                "Print receipt",
                reverse("payments:payment_print", args=[self.object.pk]),
                method="get",
                style="outline",
            )
        )
        return actions


class PaymentPrintView(PrintDocumentView):
    """The receipt a customer keeps for money handed over."""

    model = CustomerPayment
    detail_url_name = "payments:payment_detail"
    back_label = "Back to the receipt"
    heading = "Receipt"

    def get_queryset(self):
        return super().get_queryset().select_related("customer", "collected_by", "received_by")

    def number(self):
        return self.object.payment_number

    def details(self):
        payment = self.object
        return [
            ("Received from", payment.customer.name),
            ("Phone", payment.customer.phone),
            ("Date", date_text(payment.payment_date)),
            ("Paid by", payment.get_method_display()),
            ("Reference", payment.reference),
            ("Received by", person_name(payment.collected_by or payment.received_by)),
        ]

    def table(self):
        rows = [
            [allocation.invoice.invoice_number, f"{allocation.amount:,.2f}"]
            for allocation in self.object.allocations.select_related("invoice")
        ]
        return PrintTable(["Paid towards sale", "Amount (PKR)"], rows)

    def totals(self):
        payment = self.object
        lines = [("Amount received", payment.amount, True)]
        if payment.unapplied_amount > 0:
            lines.append(("Kept as credit on your account", payment.unapplied_amount, False))
        return lines

    def notes(self):
        return self.object.notes

    def closing(self):
        return "Thank you for your payment."


class ApplyCreditView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Apply what is left of a payment or a return credit to open invoices (FR-035)."""

    permission_required = "payments.add_customerpayment"
    template_name = "documents/posting_form.html"
    credit_model = None
    detail_url_name = ""

    def setup_credit(self, pk):
        self.credit = get_object_or_404(self.credit_model.objects.select_related("customer"), pk=pk)
        self.invoices = list(open_invoices(self.credit.customer))

    def make_form(self):
        data = self.request.POST if self.request.method == "POST" else None
        # The credit and the open bills are already known, so the amounts come filled in (oldest bill first).
        initial = {"expected_allocated": self.credit.allocated_amount}
        for invoice, amount in oldest_first_plan(self.credit.customer, self.credit.unapplied_amount):
            initial[f"apply_{invoice.pk}"] = amount
        return ApplyCreditForm(
            data,
            invoices=self.invoices,
            available=self.credit.unapplied_amount,
            initial=initial,
        )

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": self.nav_key,
                "heading": f"Apply {self.credit}",
                "intro": f"{money(self.credit.unapplied_amount)} is still unapplied.",
                "back_url": reverse(self.detail_url_name, args=[self.credit.pk]),
                "back_label": str(self.credit),
                "submit_label": "Apply",
            },
            status=status,
        )

    def get(self, request, pk):
        self.setup_credit(pk)
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.setup_credit(pk)
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            allocate(
                self.credit,
                form.allocations(),
                user=request.user,
                request=request,
                expected_allocated=form.cleaned_data["expected_allocated"],
            )
        except PaymentError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"{self.credit} applied.")
        return HttpResponseRedirect(reverse(self.detail_url_name, args=[self.credit.pk]))


class ApplyPaymentView(ApplyCreditView):
    credit_model = CustomerPayment
    detail_url_name = "payments:payment_detail"
    nav_key = "payments"


class ApplyReturnCreditView(ApplyCreditView):
    credit_model = SalesReturn
    detail_url_name = "sales:return_detail"
    nav_key = "returns"


# ---- Customer accounts (receivables) ----------------------------------------------------------


class AccountListView(RecordListView):
    model = Customer
    url_namespace = "payments"
    url_prefix = "account"
    nav_key = "accounts"
    title = "Customer balances"
    description = "What each customer owes. Credit is money paid or returns not yet set against a sale."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Code", "customer_code"),
        Column("Customer", "name"),
        Column("Credit limit", "credit_limit", money),
        Column("Open invoices", "owed", money),
        Column("Credit", "credit", money),
        Column("Balance", "balance", money),
    )
    search_fields = ("customer_code", "name", "phone")
    filters = (
        ListFilter(
            name="show",
            label="Show",
            options=(("open", "With a balance or credit"), ("over", "Over credit limit"), ("all", "All")),
            lookups={
                "open": Q(owed__gt=0) | Q(credit__gt=0),
                "over": Q(balance__gt=F("credit_limit")),
            },
            default="open",
        ),
    )

    def get_permission_required(self):
        return (VIEW_PAYMENTS,)

    def base_queryset(self):
        return Customer.objects.annotate(
            owed=_per_customer(SalesInvoice.objects, "total", "settled_amount"),
            credit=_per_customer(CustomerPayment.objects, "amount", "allocated_amount")
            + _per_customer(SalesReturn.objects, "credit_amount", "allocated_amount"),
        ).annotate(balance=F("owed") - F("credit"))


class AccountDetailView(DocumentDetailView):
    model = Customer
    nav_key = "accounts"
    list_url_name = "payments:account_list"
    list_label = "Customer balances"

    def get_permission_required(self):
        return (VIEW_PAYMENTS,)

    def status(self):
        balance = customer_balance(self.object)
        if balance > self.object.credit_limit:
            return "Over credit limit", "danger"
        if balance > 0:
            return "Owes", "warn"
        return ("In credit", "ok") if balance < 0 else ("Clear", "ok")

    def next_step(self):
        customer = self.object
        owed = customer_balance(customer)
        if owed > 0:
            count = len(open_invoices(customer))
            return f"This customer owes {money(owed)} on {count} open sale(s). Press Money received."
        if owed < 0:
            return "This customer is in credit. The credit can be used against a new sale."
        return "Nothing is owed."

    def document_fields(self):
        customer = self.object
        return [
            ("Balance", money(customer_balance(customer))),
            ("Credit limit", money(customer.credit_limit)),
            ("Payment terms", f"{customer.payment_terms_days} days"),
            ("Price list", customer.get_price_type_display()),
            ("Salesman", str(customer.assigned_salesman) if customer.assigned_salesman else ""),
            ("Phone", customer.phone),
        ]

    def document_sections(self):
        customer = self.object
        today = timezone.localdate()
        invoices = [
            [
                link(invoice.invoice_number, reverse("sales:invoice_detail", args=[invoice.pk])),
                date_text(invoice.invoice_date),
                date_text(invoice.due_date) + (" (overdue)" if invoice.is_overdue(today) else ""),
                money(invoice.total),
                money(invoice.balance_due),
            ]
            for invoice in open_invoices(customer)
        ]
        credits = [
            [
                link(payment.payment_number, reverse("payments:payment_detail", args=[payment.pk])),
                "Payment",
                date_text(payment.payment_date),
                money(payment.unapplied_amount),
            ]
            for payment in CustomerPayment.objects.filter(customer=customer, allocated_amount__lt=F("amount"))
        ] + [
            [
                link(credit.return_number, reverse("sales:return_detail", args=[credit.pk])),
                "Return credit",
                date_text(credit.return_date),
                money(credit.unapplied_amount),
            ]
            for credit in SalesReturn.objects.filter(
                customer=customer, allocated_amount__lt=F("credit_amount")
            )
        ]
        holdings = [
            [row.container_type.name, str(row.quantity)]
            for row in CustomerContainerBalance.objects.filter(customer=customer).select_related(
                "container_type"
            )
        ]
        payments = [
            [
                link(payment.payment_number, reverse("payments:payment_detail", args=[payment.pk])),
                date_text(payment.payment_date),
                payment.get_method_display(),
                money(payment.amount),
            ]
            for payment in CustomerPayment.objects.filter(customer=customer)[:20]
        ]
        return [
            Section(
                "Open invoices",
                ["Sale", "Date", "Due", "Total", "Balance"],
                invoices,
                empty="No open invoices.",
                numeric_from=3,
            ),
            Section(
                "Unapplied credit",
                ["Document", "Kind", "Date", "Unapplied"],
                credits,
                empty="No unapplied credit.",
                numeric_from=3,
            ),
            Section(
                "Containers held",
                ["Container", "Quantity"],
                holdings,
                empty="No containers recorded.",
                numeric_from=1,
            ),
            Section(
                "Recent payments",
                ["Receipt", "Date", "Paid by", "Amount"],
                payments,
                empty="No payments yet.",
                numeric_from=3,
            ),
        ]

    def document_actions(self):
        if self.request.user.has_perm("payments.add_customerpayment"):
            return [
                Action(
                    "Money received",
                    f"{reverse('payments:payment_create')}?customer={self.object.pk}",
                    method="get",
                )
            ]
        return []


# ---- Supplier payments ----------------------------------------------------------------------------


def journal_link(document, event: str = ""):
    entry = JournalEntry.objects.filter(posting_key=source_key(document, event)).first()
    return link(entry.entry_number, reverse("accounting:journal_detail", args=[entry.pk])) if entry else ""


class SupplierPaymentListView(RecordListView):
    date_field = "payment_date"
    model = SupplierPayment
    url_namespace = "payments"
    url_prefix = "supplier_payment"
    nav_key = "supplier_payments"
    title = "Pay supplier"
    row_opens_detail = True
    add_label = "New payment to supplier"
    related_links = (("Supplier balances", "payments:supplier_balances", "payments.view_supplierpayment"),)
    columns = (
        Column("Payment", "payment_number"),
        Column("Date", "payment_date"),
        Column("Supplier", "supplier.name"),
        Column("Paid from", "paid_from"),
        Column("Amount", "amount", money),
        Column("Reference", "reference"),
    )
    search_fields = ("payment_number", "reference", "supplier__name", "supplier__supplier_code")
    select_related = ("supplier", "paid_from")


class SupplierPaymentCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "payments.add_supplierpayment"
    template_name = "documents/posting_form.html"

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "supplier_payments",
                "heading": "Pay supplier",
                "intro": "The payment reduces what is owed to the supplier for goods received. Paying more "
                "than is owed leaves an advance with the supplier.",
                "back_url": reverse("payments:supplier_payment_list"),
                "back_label": "Pay supplier",
                "submit_label": "Save payment",
                "next_url": next_url(self.request),
            },
            status=status,
        )

    def get(self, request):
        # "Pay supplier" on a stock receipt opens this page with that supplier already chosen.
        return self.render_form(SupplierPaymentForm(initial={"supplier": request.GET.get("supplier")}))

    def post(self, request):
        form = SupplierPaymentForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        data = form.cleaned_data
        try:
            payment = pay_supplier(
                supplier=data["supplier"],
                amount=data["amount"],
                payment_date=data["payment_date"],
                paid_from=data["paid_from"],
                reference=data["reference"],
                notes=data["notes"],
                user=request.user,
                submission_key=data["submission_key"],
                request=request,
            )
        except PaymentError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Payment to supplier saved ({payment.payment_number}).")
        return HttpResponseRedirect(
            next_url(request) or reverse("payments:supplier_payment_detail", args=[payment.pk])
        )


class SupplierPaymentDetailView(DocumentDetailView):
    model = SupplierPayment
    nav_key = "supplier_payments"
    list_url_name = "payments:supplier_payment_list"
    list_label = "Pay supplier"

    def status(self):
        return "Paid", "ok"

    def document_fields(self):
        payment = self.object
        return [
            ("Supplier", str(payment.supplier)),
            ("Payment date", date_text(payment.payment_date)),
            ("Amount", money(payment.amount)),
            ("Paid from", str(payment.paid_from)),
            ("Reference", payment.reference),
            ("Supplier balance now", money(balance("accounts_payable", party=payment.supplier))),
            ("Journal entry", journal_link(payment)),
            ("Recorded by", f"{payment.paid_by} on {when(payment.posted_at)}"),
            ("Notes", payment.notes),
        ]

    def document_actions(self):
        return [
            Action(
                "Print payment slip",
                reverse("payments:supplier_payment_print", args=[self.object.pk]),
                method="get",
                style="outline",
            )
        ]


class SupplierPaymentPrintView(PrintDocumentView):
    """The slip a supplier gets to show what was paid and what is still owed to them."""

    model = SupplierPayment
    detail_url_name = "payments:supplier_payment_detail"
    back_label = "Back to the payment"
    heading = "Payment to supplier"

    def get_queryset(self):
        return super().get_queryset().select_related("supplier", "paid_from", "paid_by")

    def number(self):
        return self.object.payment_number

    def details(self):
        payment = self.object
        return [
            ("Paid to", payment.supplier.name),
            ("Phone", payment.supplier.phone),
            ("Payment date", date_text(payment.payment_date)),
            ("Paid from", payment.paid_from.name),
            ("Reference", payment.reference),
            ("Paid by", person_name(payment.paid_by)),
        ]

    def totals(self):
        payment = self.object
        lines = [("Amount paid", payment.amount, True)]
        owed = balance("accounts_payable", party=payment.supplier)
        if owed > 0:
            lines.append(("Still to pay you today", owed, False))
        return lines

    def notes(self):
        return self.object.notes

    def closing(self):
        return "This confirms the payment above made by AQUA SURE."


class SupplierBalanceListView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What is owed to each supplier, straight from the accounts payable sub-ledger."""

    permission_required = "payments.view_supplierpayment"
    template_name = "accounting/report.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        payable = account_for("accounts_payable")
        rows = (
            JournalLine.objects.filter(account=payable)
            .values("supplier", "supplier__name", "supplier__supplier_code")
            .annotate(owed=Sum("credit") - Sum("debit"))
            .exclude(owed=0)
            .order_by("supplier__name")
        )
        total = sum((row["owed"] for row in rows), Decimal("0"))
        context.update(
            {
                "nav_key": "supplier_payments",
                "title": "Supplier balances",
                "back_link": back_link_context(
                    self.request.user,
                    (
                        "Pay supplier",
                        "payments:supplier_payment_list",
                        "payments.view_supplierpayment",
                    ),
                ),
                "intro": "Goods received less payments made. A negative balance is an advance paid to "
                "the supplier.",
                "sections": [
                    Section(
                        "Suppliers",
                        ["Supplier", "Code", "Owed"],
                        [
                            [row["supplier__name"], row["supplier__supplier_code"], f"{row['owed']:,.2f}"]
                            for row in rows
                        ],
                        empty="Nothing is owed to suppliers.",
                        footer=["Total", "", f"{total:,.2f}"],
                        numeric_from=2,
                    )
                ],
            }
        )
        return context
