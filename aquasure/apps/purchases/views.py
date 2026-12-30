from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Max, Q
from django.forms import HiddenInput
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounting.services import balance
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
    next_url,
)
from apps.core.formats import show_date
from apps.core.printing import PrintDocumentView, PrintTable, person_name, price_text
from apps.payments.forms import SupplierPaymentForm

from .forms import PurchaseItemFormSet, PurchaseOrderForm, ReceiptForm
from .models import RECEIVABLE_STATUSES, PurchaseOrder, PurchaseReceipt, PurchaseStatus
from .services import (
    PurchaseError,
    ReceiptLine,
    approve_purchase,
    assign_purchase_number,
    cancel_purchase,
    close_purchase,
    outstanding_items,
    receive_goods,
)

# Orders that may go to the supplier: a draft can still change and a cancelled order is void.
SENDABLE_STATUSES = (PurchaseStatus.APPROVED, PurchaseStatus.PARTIALLY_RECEIVED, PurchaseStatus.RECEIVED)

# Orders where some material has come in, so there is something to pay for.
ARRIVED_STATUSES = (PurchaseStatus.PARTIALLY_RECEIVED, PurchaseStatus.RECEIVED, PurchaseStatus.CLOSED)

STATUS_TONES = {
    PurchaseStatus.DRAFT: "muted",
    PurchaseStatus.APPROVED: "ok",
    PurchaseStatus.PARTIALLY_RECEIVED: "warn",
    PurchaseStatus.RECEIVED: "ok",
    PurchaseStatus.CANCELLED: "danger",
    PurchaseStatus.CLOSED: "muted",
}


def link(text, url):
    return {"text": text, "url": url}


# ---- Purchase orders -------------------------------------------------------------------------------


OPEN_STATUSES = (PurchaseStatus.DRAFT, *RECEIVABLE_STATUSES)


class PurchaseViewMixin:
    model = PurchaseOrder
    form_class = PurchaseOrderForm
    url_namespace = "purchases"
    url_prefix = "purchase"
    nav_key = "purchase_orders"
    add_links = {"supplier": ("suppliers:supplier_create", "Add a new supplier")}

    def base_context(self):
        return super().base_context() | {"verbose_name_plural": "order material"}


class PurchaseListView(PurchaseViewMixin, RecordListView):
    date_field = "order_date"
    title = "Order material"
    add_label = "New order to supplier"
    row_opens_detail = True
    columns = (
        Column("Number", "purchase_number"),
        Column("Supplier", "supplier.name"),
        Column("Order date", "order_date"),
        Column("Expected", "expected_date"),
        Column("Status", "get_status_display"),
        Column("Total", "total", money),
    )
    search_fields = ("purchase_number", "supplier__name", "supplier__supplier_code")
    select_related = ("supplier",)
    description = "Orders still to come. A fully received order leaves this list; History has them all."

    def base_queryset(self):
        return super().base_queryset().filter(status__in=OPEN_STATUSES)

    def row_action(self, obj):
        if obj.status in RECEIVABLE_STATUSES and self.request.user.has_perm("purchases.add_purchasereceipt"):
            return "Receive", reverse("purchases:receipt_create", args=[obj.pk])
        return "", ""


class PurchaseHistoryView(PurchaseListView):
    """Every order, finished and cancelled ones too, with the day its material last arrived."""

    nav_key = "purchase_history"
    title = "History"
    description = "Every order: what was ordered, when it arrived and what it cost."
    create_allowed = False
    columns = (
        Column("Number", "purchase_number"),
        Column("Supplier", "supplier.name"),
        Column("Order date", "order_date"),
        Column("Arrived on", "arrived_on"),
        Column("Status", "get_status_display"),
        Column("Total", "total", money),
    )
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("all", "All"), *PurchaseStatus.choices),
            lookups={value: Q(status=value) for value in PurchaseStatus.values},
            default="all",
        ),
    )

    def base_queryset(self):
        return PurchaseOrder.objects.annotate(arrived_on=Max("receipts__received_date")).order_by(
            "-order_date", "-pk"
        )


class PurchaseFormMixin(PurchaseViewMixin):
    record_name = "order to supplier"
    formset_class = PurchaseItemFormSet
    formset_title = "Items"
    formset_item_name = "item"
    formset_hint = (
        "Leave unused rows empty. Totals are calculated when you save. Tick Delete to remove a line."
    )
    success_to_detail = True
    approve_permission = "purchases.approve_purchaseorder"
    approve_errors = (PurchaseError,)
    place_label = "Place order"

    def approve(self, obj):
        approve_purchase(obj, user=self.request.user, request=self.request)

    def after_save(self, formset):
        for item in self.object.items.all():
            item.calculate()
            item.save(update_fields=["line_total"])
        self.object.recalculate_totals()
        self.object.save(update_fields=["subtotal", "discount_total", "tax_total", "total", "updated_at"])


class PurchaseCreateView(PurchaseFormMixin, RecordCreateView):
    def prepare_instance(self, instance):
        assign_purchase_number(instance)
        instance.created_by = self.request.user


class PurchaseUpdateView(PurchaseFormMixin, RecordUpdateView):
    def can_edit(self, obj):
        return obj.is_editable


class PurchaseDetailView(DocumentDetailView):
    model = PurchaseOrder
    nav_key = "purchase_orders"
    list_url_name = "purchases:purchase_list"
    list_label = "Order material"

    def status(self):
        return self.object.get_status_display(), STATUS_TONES[self.object.status]

    def can_pay_supplier(self) -> bool:
        return self.request.user.has_perm("payments.add_supplierpayment")

    def can_see_payables(self) -> bool:
        return self.request.user.has_perm("payments.view_supplierpayment")

    def owed_to_supplier(self):
        """What AQUA SURE owes this supplier now, or None for someone who may not see it."""
        if not self.can_see_payables():
            return None
        return balance("accounts_payable", party=self.object.supplier)

    def has_arrived(self) -> bool:
        return self.object.status in ARRIVED_STATUSES

    def flow_steps(self):
        po = self.object
        if po.status == PurchaseStatus.CANCELLED:
            return []
        approved = po.status != PurchaseStatus.DRAFT
        arrived = self.has_arrived()
        owed = self.owed_to_supplier() if arrived else None
        paid = arrived and owed is not None and owed <= 0
        states = [
            STEP_DONE,
            STEP_DONE if approved else STEP_NOW,
            STEP_DONE if arrived else (STEP_NOW if approved else STEP_LATER),
            STEP_DONE if paid else (STEP_NOW if arrived else STEP_LATER),
        ]
        labels = ("Write the order", "Approve", "Receive material", "Pay supplier")
        return [Step(label, state) for label, state in zip(labels, states, strict=True)]

    def next_step(self):
        po = self.object
        if po.status == PurchaseStatus.DRAFT:
            return "Check the items, then press Approve."
        if po.status == PurchaseStatus.APPROVED:
            return "Print the order for the supplier. When the material comes, fill in the form below."
        if po.status == PurchaseStatus.PARTIALLY_RECEIVED:
            return "Fill in the form below when the rest comes, or close the order if it will not come."
        if self.has_arrived():
            owed = self.owed_to_supplier()
            if owed is None:
                return ""
            if owed > 0:
                return (
                    f"We owe this supplier {money(owed)}. Fill in the Pay supplier form below when you pay."
                )
            return "Nothing is owed to this supplier."
        return ""

    def inline_forms(self):
        """Receive the material and pay the supplier on this page, not on other screens."""
        po, forms = self.object, []
        if po.status in RECEIVABLE_STATUSES and self.request.user.has_perm("purchases.add_purchasereceipt"):
            forms.append(
                InlineForm(
                    "Receive stock",
                    "The quantity ordered is already filled in. If everything came, just press "
                    "Receive stock. If some is missing or bad, change the numbers first.",
                    ReceiptForm(
                        items=outstanding_items(po),
                        auto_id="receive_%s",
                        initial={"warehouse": po.warehouse_id, "received_date": timezone.localdate()},
                    ),
                    reverse("purchases:receipt_create", args=[po.pk]),
                    "purchases/_receive_fields.html",
                    "Receive stock",
                    css_id="receive-stock",
                )
            )
        owed = self.owed_to_supplier() if self.has_arrived() and self.can_pay_supplier() else None
        if owed is not None and owed > 0:
            pay_form = SupplierPaymentForm(
                auto_id="pay_%s", initial={"supplier": po.supplier_id, "amount": owed}
            )
            pay_form.fields["supplier"].widget = HiddenInput()
            forms.append(
                InlineForm(
                    "Pay supplier",
                    f"We owe {po.supplier} {money(owed)}. Change the amount if you pay only part of it.",
                    pay_form,
                    reverse("payments:supplier_payment_create"),
                    "documents/_inline_fields.html",
                    "Save payment",
                    css_id="pay-supplier",
                )
            )
        return forms

    def document_fields(self):
        po = self.object
        owed = self.owed_to_supplier()
        owed_field = [("We owe this supplier", money(owed))] if owed is not None else []
        return [
            ("Supplier", str(po.supplier)),
            *owed_field,
            ("Receive into", str(po.warehouse)),
            ("Order date", show_date(po.order_date)),
            ("Expected", show_date(po.expected_date) if po.expected_date else ""),
            ("Total", money(po.total)),
            ("Created by", str(po.created_by)),
            (
                "Approved by",
                f"{po.approved_by} on {show_date(po.approved_at)}" if po.approved_by else "",
            ),
            (
                "Closed by",
                f"{po.closed_by} on {show_date(po.closed_at)}: {po.close_reason}" if po.closed_by else "",
            ),
            ("Notes", po.notes),
        ]

    def document_sections(self):
        po = self.object
        items = po.items.select_related("raw_material__unit")
        rows = [
            [
                str(item.raw_material),
                f"{quantity(item.ordered_qty)} {item.raw_material.unit.symbol}",
                quantity(item.accepted_qty),
                quantity(item.rejected_qty),
                quantity(item.outstanding_qty),
                f"{item.unit_price:,.4f}",
                money(item.discount),
                money(item.tax),
                money(item.line_total),
            ]
            for item in items
        ]
        footer = [
            "Totals",
            "",
            "",
            "",
            "",
            money(po.subtotal),
            money(po.discount_total),
            money(po.tax_total),
            money(po.total),
        ]
        receipts = [
            [
                link(receipt.receipt_number, reverse("purchases:receipt_detail", args=[receipt.pk])),
                show_date(receipt.received_date),
                str(receipt.received_by),
                str(receipt.warehouse),
            ]
            for receipt in po.receipts.select_related("received_by", "warehouse")
        ]
        return [
            Section(
                "Items",
                [
                    "Material",
                    "Ordered",
                    "Good",
                    "Rejected",
                    "Outstanding",
                    "Unit price",
                    "Discount",
                    "Tax",
                    "Line total",
                ],
                rows,
                footer=footer,
                numeric_from=1,
            ),
            Section(
                "Material that arrived",
                ["Receipt", "Date", "Received by", "Godown"],
                receipts,
                empty="Nothing received yet.",
            ),
        ]

    def document_actions(self):
        po, user, actions = self.object, self.request.user, []
        if po.is_editable and user.has_perm("purchases.change_purchaseorder"):
            actions.append(
                Action(
                    "Edit", reverse("purchases:purchase_update", args=[po.pk]), method="get", style="outline"
                )
            )
        if po.is_editable and user.has_perm("purchases.approve_purchaseorder"):
            actions.append(Action("Approve", reverse("purchases:purchase_approve", args=[po.pk])))
        if po.status in SENDABLE_STATUSES:
            actions.append(
                Action(
                    "Print order",
                    reverse("purchases:purchase_print", args=[po.pk]),
                    method="get",
                    style="outline",
                )
            )
        if po.status == PurchaseStatus.PARTIALLY_RECEIVED and user.has_perm("purchases.change_purchaseorder"):
            actions.append(
                Action(
                    "Close order, the rest will not come",
                    reverse("purchases:purchase_close", args=[po.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Why will the rest not come?",
                )
            )
        if (
            po.status in (PurchaseStatus.DRAFT, PurchaseStatus.APPROVED)
            and not po.receipts.exists()
            and user.has_perm("purchases.change_purchaseorder")
        ):
            actions.append(
                Action(
                    "Cancel purchase order",
                    reverse("purchases:purchase_cancel", args=[po.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for cancelling",
                )
            )
        return actions


class PurchasePrintView(PrintDocumentView):
    """The order as the supplier should see it: what to bring, how many, at what price, and where."""

    model = PurchaseOrder
    detail_url_name = "purchases:purchase_detail"
    back_label = "Back to the order"
    heading = "Order to supplier"

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(status__in=SENDABLE_STATUSES)
            .select_related("supplier", "warehouse", "approved_by")
        )

    def number(self):
        return self.object.purchase_number

    def details(self):
        po, supplier = self.object, self.object.supplier
        terms = supplier.payment_terms_days
        return [
            ("Supplier", supplier.name),
            ("Contact", supplier.contact_person),
            ("Phone", supplier.phone),
            ("Address", supplier.address),
            ("Deliver to", ", ".join(part for part in (po.warehouse.name, po.warehouse.address) if part)),
            ("Order date", show_date(po.order_date)),
            ("Needed by", show_date(po.expected_date) if po.expected_date else ""),
            ("Payment terms", f"{terms} days" if terms else ""),
        ]

    def table(self):
        items = list(self.object.items.select_related("raw_material__unit"))
        with_discount = any(item.discount for item in items)
        with_tax = any(item.tax for item in items)
        headers = ["Item", "Quantity", "Price each (PKR)"]
        if with_discount:
            headers.append("Discount (PKR)")
        if with_tax:
            headers.append("Tax (PKR)")
        headers.append("Amount (PKR)")
        rows = []
        for item in items:
            row = [
                str(item.raw_material),
                f"{quantity(item.ordered_qty)} {item.raw_material.unit.symbol}",
                price_text(item.unit_price),
            ]
            if with_discount:
                row.append(f"{item.discount:,.2f}")
            if with_tax:
                row.append(f"{item.tax:,.2f}")
            row.append(f"{item.line_total:,.2f}")
            rows.append(row)
        return PrintTable(headers, rows)

    def totals(self):
        po = self.object
        lines = []
        if po.discount_total or po.tax_total:
            lines.append(("Items", po.subtotal, False))
            if po.discount_total:
                lines.append(("Discount", po.discount_total, False))
            if po.tax_total:
                lines.append(("Tax", po.tax_total, False))
        lines.append(("Total", po.total, True))
        return lines

    def notes(self):
        return self.object.notes

    def closing(self):
        return (
            f"Please deliver the items above to {self.object.warehouse.name} and send your bill with them. "
            f"Write {self.object.purchase_number} on your bill and delivery note."
        )

    def signed_off(self):
        po = self.object
        if not po.approved_by:
            return ""
        return f"Approved by {person_name(po.approved_by)} on {show_date(po.approved_at)}."


class ApprovePurchaseView(DocumentActionView):
    model = PurchaseOrder
    permission_required = "purchases.approve_purchaseorder"
    errors = (PurchaseError,)
    success_message = "Purchase order {document.purchase_number} approved."
    detail_url_name = "purchases:purchase_detail"

    def perform(self, document, reason):
        return approve_purchase(document, user=self.request.user, request=self.request)


class CancelPurchaseView(DocumentActionView):
    model = PurchaseOrder
    permission_required = "purchases.change_purchaseorder"
    errors = (PurchaseError,)
    success_message = "Purchase order {document.purchase_number} cancelled."
    detail_url_name = "purchases:purchase_detail"

    def perform(self, document, reason):
        return cancel_purchase(document, user=self.request.user, reason=reason, request=self.request)


class ClosePurchaseView(DocumentActionView):
    model = PurchaseOrder
    permission_required = "purchases.change_purchaseorder"
    errors = (PurchaseError,)
    success_message = "Order {document.purchase_number} closed. You will find it in History."
    detail_url_name = "purchases:purchase_detail"

    def perform(self, document, reason):
        return close_purchase(document, user=self.request.user, reason=reason, request=self.request)


# ---- Goods receipts ----------------------------------------------------------------------------------


class ReceiveGoodsView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "purchases.add_purchasereceipt"
    template_name = "purchases/receive.html"

    def setup_purchase(self, pk):
        self.purchase = get_object_or_404(
            PurchaseOrder.objects.select_related("supplier", "warehouse"), pk=pk
        )
        self.items = outstanding_items(self.purchase)

    def make_form(self):
        data = self.request.POST if self.request.method == "POST" else None
        return ReceiptForm(
            data,
            items=self.items,
            initial={"warehouse": self.purchase.warehouse_id, "received_date": timezone.localdate()},
        )

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "purchase": self.purchase,
                "nav_key": "purchase_orders",
                "detail_url": reverse("purchases:purchase_detail", args=[self.purchase.pk]),
                "next_url": next_url(self.request),
            },
            status=status,
        )

    def closed_response(self):
        messages.error(self.request, f"{self.purchase.purchase_number} is not open for receiving.")
        return HttpResponseRedirect(reverse("purchases:purchase_detail", args=[self.purchase.pk]))

    def get(self, request, pk):
        self.setup_purchase(pk)
        if self.purchase.status not in RECEIVABLE_STATUSES:
            return self.closed_response()
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.setup_purchase(pk)
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        existing = PurchaseReceipt.objects.filter(submission_key=form.cleaned_data["submission_key"]).first()
        if existing is None and self.purchase.status not in RECEIVABLE_STATUSES:
            return self.closed_response()
        try:
            receipt = receive_goods(
                self.purchase,
                lines=[
                    ReceiptLine(item, accepted, rejected) for item, accepted, rejected in form.quantities()
                ],
                warehouse=form.cleaned_data["warehouse"],
                received_date=form.cleaned_data["received_date"],
                user=request.user,
                submission_key=form.cleaned_data["submission_key"],
                notes=form.cleaned_data["notes"],
                request=request,
            )
        except PurchaseError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Stock received and added to the godown ({receipt.receipt_number}).")
        return HttpResponseRedirect(
            next_url(request) or reverse("purchases:receipt_detail", args=[receipt.pk])
        )


class ReceiptListView(RecordListView):
    date_field = "received_date"
    model = PurchaseReceipt
    url_namespace = "purchases"
    url_prefix = "receipt"
    nav_key = "purchase_history"
    title = "Material that arrived"
    description = "Stock that arrived from suppliers. To receive stock, open an approved order to a supplier."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Receipt", "receipt_number"),
        Column("Date", "received_date"),
        Column("Order to supplier", "purchase.purchase_number"),
        Column("Supplier", "purchase.supplier.name"),
        Column("Godown", "warehouse.name"),
        Column("Received by", "received_by"),
    )
    search_fields = ("receipt_number", "purchase__purchase_number", "purchase__supplier__name")
    select_related = ("purchase__supplier", "warehouse", "received_by")


class ReceiptDetailView(DocumentDetailView):
    model = PurchaseReceipt
    nav_key = "purchase_history"
    list_url_name = "purchases:purchase_history"
    list_label = "History"

    def status(self):
        return "Received", "ok"

    def document_fields(self):
        receipt = self.object
        movement = receipt.stock_movement
        return [
            (
                "Order to supplier",
                link(
                    receipt.purchase.purchase_number,
                    reverse("purchases:purchase_detail", args=[receipt.purchase_id]),
                ),
            ),
            ("Supplier", str(receipt.purchase.supplier)),
            ("Godown", str(receipt.warehouse)),
            ("Received on", show_date(receipt.received_date)),
            ("Received by", str(receipt.received_by)),
            (
                "Stock movement",
                link(movement.movement_number, reverse("inventory:movement_detail", args=[movement.pk]))
                if movement
                else "None (nothing accepted)",
            ),
            ("Notes", receipt.notes),
        ]

    def document_sections(self):
        rows = [
            [
                str(item.purchase_item.raw_material),
                quantity(item.received_qty),
                quantity(item.accepted_qty),
                quantity(item.rejected_qty),
                money(item.unit_cost),
                money(item.accepted_qty * item.unit_cost),
            ]
            for item in self.object.items.select_related("purchase_item__raw_material")
        ]
        return [
            Section(
                "Items",
                ["Material", "Received", "Good", "Rejected", "Cost each", "Value of good quantity"],
                rows,
                numeric_from=1,
                note="Cost each is rounded to 2 decimals; the value uses the exact cost.",
            )
        ]

    def document_actions(self):
        if not self.request.user.has_perm("payments.add_supplierpayment"):
            return []
        url = reverse("payments:supplier_payment_create")
        return [Action("Pay supplier", f"{url}?supplier={self.object.purchase.supplier_id}", method="get")]
