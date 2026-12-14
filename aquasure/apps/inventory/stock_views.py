"""Stock on hand, the movement ledger, and stock adjustments."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import F, Q, Sum
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.crud import Column, ListFilter, RecordListView, money, quantity
from apps.core.documents import Action, DocumentActionView, DocumentDetailView, Section
from apps.core.formats import show_date, show_datetime

from .models import MovementType, StockBalance, StockMovement, Warehouse, WarehouseType
from .services import REVERSIBLE_TYPES, StockError, StockLine, post_adjustment, reverse_movement
from .stock_forms import DIRECTION_IN, AdjustmentForm, AdjustmentLineFormSet, item_choices

SOURCE_DETAIL_URLS = {
    "purchases.purchasereceipt": "purchases:receipt_detail",
    "production.productionbatch": "production:batch_detail",
    "inventory.stockmovement": "inventory:movement_detail",
    "sales.salesinvoice": "sales:invoice_detail",
    "sales.salesreturn": "sales:return_detail",
    "route_sales.salesmanload": "route_sales:load_detail",
}


def link(text: str, url: str) -> dict:
    return {"text": text, "url": url}


def source_link(movement: StockMovement):
    url_name = SOURCE_DETAIL_URLS.get(movement.source_type)
    if not url_name or not movement.source_id:
        return movement.source_number
    return link(movement.source_number, reverse(url_name, args=[movement.source_id]))


def item_unit(record) -> str:
    if record.raw_material_id:
        return record.raw_material.unit.symbol
    return "units"


def minimum_for(balance: StockBalance):
    item = balance.item
    return item.min_stock if balance.product_variant_id else item.minimum_stock


def stock_status(balance: StockBalance) -> str:
    """The minimum level is for the main godowns, as on Home. Damaged and vehicle stock has none to keep."""
    if balance.warehouse.warehouse_type != WarehouseType.MAIN:
        return ""
    minimum = minimum_for(balance)
    if minimum and balance.quantity_on_hand < minimum:
        return "Below minimum"
    return "OK"


BELOW_MINIMUM = Q(warehouse__warehouse_type=WarehouseType.MAIN) & (
    Q(product_variant__min_stock__gt=F("quantity_on_hand"))
    | Q(raw_material__minimum_stock__gt=F("quantity_on_hand"))
)


class StockBalanceListView(RecordListView):
    model = StockBalance
    url_namespace = "inventory"
    url_prefix = "balance"
    nav_key = "stock"
    title = "Stock in godown"
    description = "How much of each item is in each godown, and its average cost."
    create_allowed = False
    columns = (
        Column("Item", lambda b: b.item),
        Column("Type", lambda b: "Product" if b.product_variant_id else "Raw material"),
        Column("Godown", "warehouse.name"),
        Column("On hand", lambda b: f"{quantity(b.quantity_on_hand)} {item_unit(b)}"),
        Column("Average cost", "average_cost", lambda v: f"PKR {v:,.4f}"),
        Column("Value", "value", money),
        Column("Status", stock_status),
    )
    search_fields = (
        "product_variant__sku",
        "product_variant__product__name",
        "raw_material__name",
        "raw_material__material_code",
    )
    select_related = (
        "warehouse",
        "product_variant__product",
        "product_variant__capacity_unit",
        "raw_material__unit",
    )

    @property
    def filters(self):
        warehouses = tuple((str(w.pk), w.name) for w in Warehouse.objects.filter(active=True))
        return (
            ListFilter(
                name="warehouse",
                label="Godown",
                options=(("", "All warehouses"), *warehouses),
                lookups={value: Q(warehouse_id=int(value)) for value, _ in warehouses},
            ),
            ListFilter(
                name="kind",
                label="Item type",
                options=(("", "All items"), ("products", "Products"), ("materials", "Raw materials")),
                lookups={
                    "products": Q(product_variant__isnull=False),
                    "materials": Q(raw_material__isnull=False),
                },
            ),
            ListFilter(
                name="level",
                label="Stock level",
                options=(("", "All"), ("below", "Below minimum"), ("in_stock", "In stock")),
                lookups={"below": BELOW_MINIMUM, "in_stock": Q(quantity_on_hand__gt=0)},
            ),
        )

    def get_queryset(self):
        return (
            super().get_queryset().order_by("warehouse__name", "raw_material__name", "product_variant__sku")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        total = self.get_queryset().aggregate(total=Sum("total_value"))["total"]
        context["summary"] = f"Total value of the stock listed: {money(total or 0)}"
        context["related_links"] = (
            [{"label": "Stock in and out", "url": reverse("inventory:movement_list")}]
            if self.request.user.has_perm("inventory.view_stockmovement")
            else []
        )
        if self.request.user.has_perm("inventory.add_stockmovement"):
            context["can_add"] = True
            context["add_label"] = "Adjust stock"
            context["create_url"] = reverse("inventory:adjustment_create")
        return context


class StockMovementListView(RecordListView):
    back_link = ("Stock", "inventory:balance_list", "inventory.view_stockbalance")
    model = StockMovement
    url_namespace = "inventory"
    url_prefix = "movement"
    nav_key = "movements"
    title = "Stock in and out"
    description = (
        "Every time stock came in or went out. Entries are never changed; a mistake is fixed by a new entry."
    )
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Number", "movement_number"),
        Column("Date", "movement_date"),
        Column("Type", "get_movement_type_display"),
        Column("Godown", "warehouse.name"),
        Column("Source", "source_number"),
        Column("Saved by", "posted_by"),
    )
    search_fields = ("movement_number", "source_number", "notes")
    select_related = ("warehouse", "posted_by")
    filters = (
        ListFilter(
            name="type",
            label="Type",
            options=(("", "All types"), *MovementType.choices),
            lookups={value: Q(movement_type=value) for value in MovementType.values},
        ),
    )


class StockMovementDetailView(DocumentDetailView):
    model = StockMovement
    nav_key = "movements"
    list_url_name = "inventory:movement_list"

    def status(self):
        if hasattr(self.object, "reversed_by"):
            return "Reversed", "warn"
        return "Saved", "ok"

    def document_fields(self):
        movement = self.object
        fields = [
            ("Type", movement.get_movement_type_display()),
            ("Date", show_date(movement.movement_date)),
            ("Godown", str(movement.warehouse)),
            ("Source", source_link(movement)),
            ("Reason", movement.get_reason_display()),
            ("Saved by", str(movement.posted_by)),
            ("Saved at", show_datetime(movement.posted_at)),
            ("Notes", movement.notes),
        ]
        reversal = getattr(movement, "reversed_by", None)
        if reversal is not None:
            fields.append(
                (
                    "Reversed by",
                    link(reversal.movement_number, reverse("inventory:movement_detail", args=[reversal.pk])),
                )
            )
        return fields

    def document_sections(self):
        lines = self.object.lines.select_related("product_variant__product", "raw_material__unit")
        rows = [
            [
                str(line.item),
                quantity(line.qty_in) if line.qty_in else "",
                quantity(line.qty_out) if line.qty_out else "",
                f"{line.unit_cost:,.4f}",
                money(line.total_cost),
                quantity(line.quantity_after),
            ]
            for line in lines
        ]
        return [
            Section(
                "Lines", ["Item", "In", "Out", "Unit cost", "Total", "Balance after"], rows, numeric_from=1
            )
        ]

    def document_actions(self):
        movement = self.object
        user = self.request.user
        if (
            movement.movement_type in REVERSIBLE_TYPES
            and not hasattr(movement, "reversed_by")
            and user.has_perm("inventory.reverse_stockmovement")
        ):
            return [
                Action(
                    "Reverse this adjustment",
                    reverse("inventory:movement_reverse", args=[movement.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for reversal",
                )
            ]
        return []


class ReverseMovementView(DocumentActionView):
    model = StockMovement
    permission_required = "inventory.reverse_stockmovement"
    errors = (StockError,)
    success_message = "Reversal {document} posted."
    detail_url_name = "inventory:movement_detail"

    def perform(self, document, reason):
        return reverse_movement(document, user=self.request.user, notes=reason, request=self.request)


class AdjustmentCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Post opening stock, count corrections, damage and losses as one adjustment movement."""

    permission_required = "inventory.add_stockmovement"
    template_name = "masterdata/form.html"

    def forms(self):
        data = self.request.POST if self.request.method == "POST" else None
        form = AdjustmentForm(data, initial={"movement_date": timezone.localdate()})
        formset = AdjustmentLineFormSet(data, prefix="items", form_kwargs={"choices": item_choices()})
        return form, formset

    def context(self, form, formset):
        return {
            "form": form,
            "formset": formset,
            "nav_key": "stock",
            "heading": "Adjust stock",
            "list_url": reverse("inventory:balance_list"),
            "verbose_name_plural": "stock on hand",
            "formset_title": "Items",
            "formset_item_name": "item",
            "formset_hint": "Leave unused rows empty. Stock removed is valued at its current average cost.",
            "form_note": "Adjustments are posted immediately and cannot be edited. A wrong adjustment is "
            "corrected by reversing it.",
        }

    def get(self, request, *args, **kwargs):
        return self.render_to_response(self.context(*self.forms()))

    def post(self, request, *args, **kwargs):
        form, formset = self.forms()
        if not (form.is_valid() and formset.is_valid()):
            return self.render_to_response(self.context(form, formset), status=400)
        lines = []
        for line_form in formset:
            item = line_form.cleaned_data.get("stock_item")
            if item is None:
                continue
            qty = line_form.cleaned_data["quantity"]
            if line_form.cleaned_data["direction"] == DIRECTION_IN:
                lines.append(StockLine(item=item, qty_in=qty, unit_cost=line_form.cleaned_data["unit_cost"]))
            else:
                lines.append(StockLine(item=item, qty_out=qty))
        data = form.cleaned_data
        already_posted = StockMovement.objects.filter(submission_key=data["submission_key"]).first()
        if already_posted is not None:
            return HttpResponseRedirect(reverse("inventory:movement_detail", args=[already_posted.pk]))
        try:
            movement = post_adjustment(
                warehouse=data["warehouse"],
                lines=lines,
                user=request.user,
                movement_date=data["movement_date"],
                reason=data["reason"],
                notes=data["notes"],
                submission_key=data["submission_key"],
                request=request,
            )
        except StockError as exc:
            form.add_error(None, str(exc))
            return self.render_to_response(self.context(form, formset), status=400)
        messages.success(request, f"Stock adjustment {movement.movement_number} posted.")
        return HttpResponseRedirect(reverse("inventory:movement_detail", args=[movement.pk]))
