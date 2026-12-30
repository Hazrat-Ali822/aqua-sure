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
from .stock_forms import (
    BOTTLES,
    DIRECTION_IN,
    MATERIALS,
    AdjustmentForm,
    AdjustmentLineFormSet,
    item_choices,
)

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
    history_link = True
    """What the bottle page and the material page share; each says which items it lists."""

    model = StockBalance
    url_namespace = "inventory"
    create_allowed = False
    adjust_label = "Adjust stock"
    adjust_url_name = "inventory:adjustment_create"

    def adjust_screen(self):
        return AdjustmentCreateView()

    columns = (
        Column("Item", lambda b: b.item),
        Column("Godown", "warehouse.name"),
        Column("On hand", lambda b: f"{quantity(b.quantity_on_hand)} {item_unit(b)}"),
        Column("Average cost", "average_cost", lambda v: f"PKR {v:,.4f}"),
        Column("Value", "value", money),
        Column("Status", stock_status),
    )
    order_by: tuple[str, ...] = ()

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
                name="level",
                label="Stock level",
                options=(("", "All"), ("below", "Below minimum"), ("in_stock", "In stock")),
                lookups={"below": BELOW_MINIMUM, "in_stock": Q(quantity_on_hand__gt=0)},
            ),
        )

    def get_queryset(self):
        return super().get_queryset().order_by(*self.order_by)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        total = self.get_queryset().aggregate(total=Sum("total_value"))["total"]
        context["summary"] = f"Total value of the stock listed: {money(total or 0)}"
        context["related_links"] = (
            [{"label": "Stock history", "url": reverse("inventory:movement_list")}]
            if self.history_link and self.request.user.has_perm("inventory.view_stockmovement")
            else []
        )
        if self.request.user.has_perm("inventory.add_stockmovement"):
            # The adjustment form sits under the list, so there is no other screen to open.
            screen = self.adjust_screen()
            screen.request = self.request
            form, formset = screen.forms()
            context["inline_adjust"] = {
                "title": self.adjust_label,
                "form": form,
                "formset": formset,
                "formset_item_name": screen.formset_item_name,
                "formset_hint": screen.formset_hint,
                "form_note": screen.form_note,
                "action_url": reverse(self.adjust_url_name),
            }
        return context


class BottleStockListView(StockBalanceListView):
    url_prefix = "bottle_stock"
    nav_key = "bottle_stock"
    title = "Inventory"
    description = (
        "Filled bottles ready to sell. The number goes up when you make bottles and down when you sell them. "
        "Bottles come in by themselves when you save them under Make bottles. "
        "Use Add bottles only for filled bottles that were not saved there."
    )
    adjust_label = "Remove bottles"
    adjust_url_name = "inventory:bottle_removal_create"

    def adjust_screen(self):
        return BottleRemovalCreateView()

    search_fields = ("product_variant__sku", "product_variant__product__name")
    select_related = ("warehouse", "product_variant__product", "product_variant__capacity_unit")
    order_by = ("warehouse__name", "product_variant__sku")

    def base_queryset(self):
        return super().base_queryset().filter(product_variant__isnull=False)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["removes"] = True  # that button takes bottles out, so it must not look like "add"
        if self.request.user.has_perm("inventory.add_stockmovement"):
            context["extra_actions"] = [
                {"label": "Add bottles", "url": reverse("inventory:bottle_add_create")}
            ]
        if self.request.user.has_perm("production.add_productionbatch"):
            context["main_action"] = {"label": "Make bottles", "url": reverse("production:batch_create")}
        return context


class MaterialStockListView(StockBalanceListView):
    # The Stock tabs above already open the history, so this page has no second link to it.
    history_link = False
    url_prefix = "material_stock"
    nav_key = "material_stock"
    title = "Material in godown"
    description = (
        "How much of each material (caps, empty bottles, labels) is in each godown, and its average cost."
    )
    search_fields = ("raw_material__name", "raw_material__material_code")
    select_related = ("warehouse", "raw_material__unit")
    order_by = ("warehouse__name", "raw_material__name")

    def base_queryset(self):
        return super().base_queryset().filter(raw_material__isnull=False)


class StockMovementListView(RecordListView):
    date_field = "movement_date"
    back_link = ("Material in godown", "inventory:material_stock_list", "inventory.view_stockbalance")
    model = StockMovement
    url_namespace = "inventory"
    url_prefix = "movement"
    nav_key = "movements"
    title = "Stock history"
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
    """Post opening stock, count corrections, damage and losses of materials as one adjustment."""

    permission_required = "inventory.add_stockmovement"
    template_name = "masterdata/form.html"
    kind = MATERIALS
    adding = False
    nav_key = "material_stock"
    heading = "Adjust stock"
    list_url_name = "inventory:material_stock_list"
    verbose_name_plural = "stock on hand"
    formset_item_name = "item"
    success_message = "Stock adjustment {number} posted."
    formset_hint = "Leave unused rows empty. Stock removed is valued at its current average cost."
    form_note = (
        "Adjustments are posted immediately and cannot be edited. A wrong adjustment is corrected by "
        "reversing it."
    )

    def forms(self):
        data = self.request.POST if self.request.method == "POST" else None
        initial = {"movement_date": timezone.localdate()}
        if self.adding:
            # So bottles do not land in the damaged godown because it is first in the list.
            initial["warehouse"] = Warehouse.objects.filter(active=True, is_default=True).first()
        form = AdjustmentForm(data, kind=self.kind, adding=self.adding, initial=initial)
        formset = AdjustmentLineFormSet(
            data,
            prefix="items",
            form_kwargs={"choices": item_choices(self.kind), "kind": self.kind, "adding": self.adding},
        )
        return form, formset

    def context(self, form, formset):
        return {
            "form": form,
            "formset": formset,
            "nav_key": self.nav_key,
            "heading": self.heading,
            "list_url": reverse(self.list_url_name),
            "verbose_name_plural": self.verbose_name_plural,
            "formset_title": "Items",
            "formset_item_name": self.formset_item_name,
            "formset_hint": self.formset_hint,
            "form_note": self.form_note,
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
        messages.success(request, self.success_message.format(number=movement.movement_number))
        return HttpResponseRedirect(reverse("inventory:movement_detail", args=[movement.pk]))


class BottleRemovalCreateView(AdjustmentCreateView):
    """Take broken, lost or miscounted bottles out of inventory."""

    kind = BOTTLES
    nav_key = "bottle_stock"
    heading = "Remove bottles"
    list_url_name = "inventory:bottle_stock_list"
    verbose_name_plural = "inventory"
    formset_item_name = "bottle size"
    success_message = "Bottles removed ({number})."
    formset_hint = "Leave unused rows empty."
    form_note = (
        "Bottles removed are posted immediately and cannot be edited. A wrong entry is corrected by "
        "reversing it."
    )


class BottleAddCreateView(BottleRemovalCreateView):
    """Put filled bottles into inventory by hand. No material is taken out of stock for them."""

    adding = True
    heading = "Add bottles"
    success_message = "Bottles added ({number})."
    formset_hint = (
        "Leave unused rows empty. This is only for bottles that are already filled. Adding them here does "
        "not take caps, labels or other material out of stock, so save newly made bottles under Make bottles."
    )
    form_note = (
        "Bottles added are posted immediately and cannot be edited. A wrong entry is corrected by "
        "reversing it."
    )
