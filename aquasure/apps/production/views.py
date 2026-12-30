from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.crud import (
    ACTIVE_FILTER,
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
from apps.core.formats import show_date, show_datetime
from apps.inventory.models import Warehouse
from apps.inventory.services import available_quantity

from .capacity import production_capacity
from .forms import BatchForm, CompleteBatchForm, QualityParameterForm, RecipeForm, RecipeItemFormSet
from .models import BatchStatus, ProductionBatch, QualityParameter, Recipe, RecipeStatus
from .services import (
    CheckEntry,
    ProductionError,
    approve_recipe,
    assign_recipe_version,
    cancel_batch,
    complete_batch,
    new_recipe_version,
    plan_batch,
)


def link(text, url):
    return {"text": text, "url": url}


def measurement(value) -> str:
    if value is None:
        return ""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


# ---- Quality parameters ------------------------------------------------------------------------------


class ParameterViewMixin:
    model = QualityParameter
    form_class = QualityParameterForm
    url_namespace = "production"
    url_prefix = "parameter"
    nav_key = "quality"

    def base_context(self):
        return super().base_context() | {"verbose_name_plural": "water tests"}


class ParameterListView(ParameterViewMixin, RecordListView):
    title = "Water tests"
    add_label = "New quality check"
    description = (
        "Water tests and their safe limits. Take the limits from your laboratory or the "
        "official standard; leave them empty if you do not know them."
    )
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Unit", "unit"),
        Column("Minimum", lambda p: measurement(p.min_value)),
        Column("Maximum", lambda p: measurement(p.max_value)),
        Column("Limit source", "limit_source"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name")
    filters = (ACTIVE_FILTER,)


class ParameterCreateView(ParameterViewMixin, RecordCreateView):
    pass


class ParameterUpdateView(ParameterViewMixin, RecordUpdateView):
    pass


# ---- Recipes ----------------------------------------------------------------------------------------------


class RecipeViewMixin:
    model = Recipe
    form_class = RecipeForm
    url_namespace = "production"
    url_prefix = "recipe"
    nav_key = "recipes"

    def base_context(self):
        return super().base_context() | {"verbose_name_plural": "what goes in a bottle"}


class RecipeListView(RecipeViewMixin, RecordListView):
    title = "What goes in a bottle"
    description = (
        "How much material each product needs. An approved recipe cannot be changed; "
        "make a new version instead."
    )
    row_opens_detail = True
    columns = (
        Column("Recipe", lambda r: f"{r.recipe_code} v{r.version}"),
        Column("Product", "product_variant"),
        Column("Output", lambda r: quantity(r.output_qty)),
        Column("Status", "get_status_display"),
        Column("Effective from", "effective_from"),
        Column("Effective to", "effective_to"),
    )
    search_fields = ("recipe_code", "product_variant__sku", "product_variant__product__name")
    select_related = ("product_variant__product", "product_variant__capacity_unit")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *RecipeStatus.choices),
            lookups={value: Q(status=value) for value in RecipeStatus.values},
        ),
    )


class RecipeFormMixin(RecipeViewMixin):
    formset_class = RecipeItemFormSet
    formset_title = "Materials (quantities for the output above)"
    formset_item_name = "material"
    formset_hint = (
        "Quantities are in each material's own unit. Leave unused rows empty; tick Delete to remove one."
    )
    success_to_detail = True


class RecipeCreateView(RecipeFormMixin, RecordCreateView):
    def prepare_instance(self, instance):
        assign_recipe_version(instance)


class RecipeUpdateView(RecipeFormMixin, RecordUpdateView):
    def can_edit(self, obj):
        return obj.is_editable


class RecipeDetailView(DocumentDetailView):
    model = Recipe
    nav_key = "recipes"
    list_url_name = "production:recipe_list"
    list_label = "What goes in a bottle"

    def status(self):
        return (
            self.object.get_status_display(),
            "ok" if self.object.status == RecipeStatus.APPROVED else "muted",
        )

    def flow_steps(self):
        approved = self.object.status == RecipeStatus.APPROVED
        return [
            Step("Write the recipe", STEP_DONE),
            Step("Approve", STEP_DONE if approved else STEP_NOW),
            Step("Use it to make bottles", STEP_NOW if approved else STEP_LATER),
        ]

    def next_step(self):
        if self.object.status == RecipeStatus.APPROVED:
            return "Ready. Plan bottles under Make bottles. To change this recipe, press New version."
        return "Check the materials, then press Approve. Only an approved recipe can be used to make bottles."

    def document_fields(self):
        recipe = self.object
        return [
            ("Product", str(recipe.product_variant)),
            ("Output", quantity(recipe.output_qty)),
            ("Effective from", show_date(recipe.effective_from)),
            ("Effective to", show_date(recipe.effective_to) if recipe.effective_to else "Open-ended"),
            (
                "Approved by",
                f"{recipe.approved_by} on {show_date(recipe.approved_at)}" if recipe.approved_by else "",
            ),
            ("Notes", recipe.notes),
        ]

    def document_sections(self):
        rows = [
            [
                str(item.raw_material),
                f"{quantity(item.quantity_required)} {item.raw_material.unit.symbol}",
                f"{measurement(item.wastage_percent)} %",
            ]
            for item in self.object.items.select_related("raw_material__unit")
        ]
        return [Section("Materials", ["Material", "Quantity", "Wastage allowance"], rows, numeric_from=1)]

    def document_actions(self):
        recipe, user, actions = self.object, self.request.user, []
        if recipe.is_editable and user.has_perm("production.change_recipe"):
            actions.append(
                Action(
                    "Edit",
                    reverse("production:recipe_update", args=[recipe.pk]),
                    method="get",
                    style="outline",
                )
            )
        if recipe.is_editable and user.has_perm("production.approve_recipe"):
            actions.append(Action("Approve", reverse("production:recipe_approve", args=[recipe.pk])))
        if recipe.status == RecipeStatus.APPROVED and user.has_perm("production.add_recipe"):
            actions.append(
                Action(
                    "New version", reverse("production:recipe_new_version", args=[recipe.pk]), style="outline"
                )
            )
        return actions


class ApproveRecipeView(DocumentActionView):
    model = Recipe
    permission_required = "production.approve_recipe"
    errors = (ProductionError,)
    success_message = "Recipe {document} approved."
    detail_url_name = "production:recipe_detail"

    def perform(self, document, reason):
        return approve_recipe(document, user=self.request.user, request=self.request)


class NewRecipeVersionView(DocumentActionView):
    model = Recipe
    permission_required = "production.add_recipe"
    errors = (ProductionError,)
    success_message = "Draft {document} created. Review it and set its start date before approval."
    detail_url_name = "production:recipe_detail"

    def perform(self, document, reason):
        return new_recipe_version(document, user=self.request.user, request=self.request)


# ---- Batches ------------------------------------------------------------------------------------------


BATCH_TONES = {BatchStatus.PLANNED: "muted", BatchStatus.COMPLETED: "ok", BatchStatus.CANCELLED: "danger"}


class BatchListView(RecordListView):
    date_field = "production_date"
    model = ProductionBatch
    url_namespace = "production"
    url_prefix = "batch"
    nav_key = "batches"
    title = "Make bottles"
    row_opens_detail = True
    add_label = "Plan bottles to make"
    columns = (
        Column("Plan", "batch_number"),
        Column("Date", "production_date"),
        Column("Product", "product_variant"),
        Column("Planned", lambda b: quantity(b.planned_qty)),
        Column("Accepted", lambda b: quantity(b.accepted_qty) if b.accepted_qty is not None else ""),
        Column("Status", "get_status_display"),
    )
    search_fields = ("batch_number", "product_variant__sku", "product_variant__product__name")
    select_related = ("product_variant__product", "product_variant__capacity_unit")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *BatchStatus.choices),
            lookups={value: Q(status=value) for value in BatchStatus.values},
        ),
    )


class BatchCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "production.add_productionbatch"
    template_name = "production/batch_form.html"

    def render_form(self, form, status=200):
        default = Warehouse.objects.filter(is_default=True).first()
        return self.render_to_response(
            {
                "form": form,
                "capacity": production_capacity(default, timezone.localdate()) if default else [],
                "nav_key": "batches",
                "heading": "Plan bottles to make",
                "list_url": reverse("production:batch_list"),
                "verbose_name_plural": "make bottles",
                "form_note": "The recipe in use on this date decides how much material each bottle needs.",
            },
            status=status,
        )

    @staticmethod
    def capacity_warning(data) -> str | None:
        """The warning when more is planned than the chosen godown's material can make."""
        for line in production_capacity(data["warehouse"], data["production_date"]):
            if line.variant == data["product_variant"]:
                if line.can_make is not None and data["planned_qty"] > line.can_make:
                    bottles = "bottle" if line.can_make == 1 else "bottles"
                    return (
                        f"Only {line.can_make} {bottles} can be made with the material in this godown "
                        f"({line.limited_by.name} runs out first). Tick the box to plan anyway."
                    )
                break
        return None

    def get(self, request):
        form = BatchForm()
        del form.fields["plan_anyway"]  # only offered once the plan is more than can be made
        return self.render_form(form)

    def post(self, request):
        form = BatchForm(request.POST)
        if not form.is_valid():
            del form.fields["plan_anyway"]  # only offered with the capacity warning
            return self.render_form(form, status=400)
        data = form.cleaned_data
        plan_anyway = data.pop("plan_anyway")
        if not plan_anyway:
            warning = self.capacity_warning(data)
            if warning:
                form.add_error(None, warning)
                return self.render_form(form)
        try:
            batch = plan_batch(user=request.user, request=request, **data)
        except ProductionError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Plan {batch.batch_number} saved.")
        return HttpResponseRedirect(reverse("production:batch_detail", args=[batch.pk]))


class BatchDetailView(DocumentDetailView):
    model = ProductionBatch
    nav_key = "batches"
    list_url_name = "production:batch_list"
    list_label = "Make bottles"

    def status(self):
        batch = self.object
        if batch.status == BatchStatus.COMPLETED and batch.has_failed_checks:
            return "Completed, quality check failed", "danger"
        return batch.get_status_display(), BATCH_TONES[batch.status]

    def short_materials(self) -> list[str]:
        """Names of the materials the godown does not hold enough of for this planned batch."""
        b = self.object
        return [
            str(row.raw_material)
            for row in b.consumptions.select_related("raw_material")
            if available_quantity(b.warehouse, row.raw_material) < row.planned_qty
        ]

    def flow_steps(self):
        b = self.object
        if b.status == BatchStatus.CANCELLED:
            return []
        made = b.status == BatchStatus.COMPLETED
        return [
            Step("Plan the batch", STEP_DONE),
            Step("Make the bottles", STEP_DONE if made else STEP_NOW),
            Step("Bottles in inventory", STEP_DONE if made else STEP_LATER),
        ]

    def next_step(self):
        b = self.object
        if b.status == BatchStatus.PLANNED:
            short = self.short_materials()
            if short:
                return (
                    f"Not enough {', '.join(short)} in the godown. Order the material first. "
                    "When the bottles are made, fill in the form below."
                )
            return "Material is ready. When the bottles are made, fill in the form below."
        if b.status == BatchStatus.COMPLETED:
            if b.has_failed_checks:
                return "A water test is outside its limits. Check these bottles before selling them."
            return f"Done. {quantity(b.accepted_qty)} good bottles were added to inventory."
        return ""

    def document_fields(self):
        b = self.object
        fields = [
            ("Product", str(b.product_variant)),
            ("Recipe", link(str(b.recipe), reverse("production:recipe_detail", args=[b.recipe_id]))),
            ("Godown", str(b.warehouse)),
            ("Production date", show_date(b.production_date)),
            ("Should make", quantity(b.planned_qty)),
            ("Supervisor", str(b.supervisor) if b.supervisor else ""),
            ("Created by", str(b.created_by)),
            ("Notes", b.notes),
        ]
        if b.status == BatchStatus.COMPLETED:
            fields += [
                ("Made", quantity(b.actual_qty)),
                *self.shortfall_fields(b),
                ("Good", quantity(b.accepted_qty)),
                ("Bad", quantity(b.rejected_qty)),
                ("Added to inventory", self.added_to_inventory(b)),
                ("Material cost", money(b.material_cost)),
                ("Cost per good bottle", f"PKR {b.unit_cost:,.2f}" if b.unit_cost is not None else ""),
                ("Completed by", f"{b.completed_by} on {show_datetime(b.completed_at)}"),
            ]
        return fields

    @staticmethod
    def added_to_inventory(b) -> str:
        if not b.accepted_qty:
            return "No bottles"
        bottles = "bottle" if b.accepted_qty == 1 else "bottles"
        return f"{quantity(b.accepted_qty)} {bottles} in {b.warehouse}"

    @staticmethod
    def shortfall_fields(b):
        if not b.shortfall_reason:
            return []
        return [("Why fewer?", b.get_shortfall_reason_display()), ("Note", b.shortfall_note)]

    def document_sections(self):
        b = self.object
        rows = []
        for row in b.consumptions.select_related("raw_material__unit"):
            unit = row.raw_material.unit.symbol
            if b.status == BatchStatus.PLANNED:
                available = available_quantity(b.warehouse, row.raw_material)
                rows.append(
                    [
                        str(row.raw_material),
                        f"{quantity(row.planned_qty)} {unit}",
                        quantity(available),
                        "Short" if available < row.planned_qty else "OK",
                    ]
                )
            else:
                rows.append(
                    [
                        str(row.raw_material),
                        f"{quantity(row.planned_qty)} {unit}",
                        quantity(row.actual_qty) if row.actual_qty is not None else "",
                        money(row.unit_cost),
                        money(row.total_cost) if row.total_cost is not None else "",
                    ]
                )
        if b.status == BatchStatus.PLANNED:
            materials = Section(
                "Materials", ["Material", "Should use", "Available now", "Availability"], rows, numeric_from=1
            )
        else:
            materials = Section(
                "Materials",
                ["Material", "Should use", "Used", "Cost each", "Total"],
                rows,
                numeric_from=1,
                footer=["Total", "", "", "", money(b.material_cost)] if b.material_cost is not None else None,
                note="Cost each is rounded to 2 decimals; the total uses the exact cost.",
            )
        checks = [
            [
                c.parameter_name,
                f"{measurement(c.measured_value)} {c.unit}".strip(),
                f"{measurement(c.min_value) or '-'} to {measurement(c.max_value) or '-'}",
                c.get_result_display(),
                c.remarks,
            ]
            for c in b.quality_checks.all()
        ]
        return [
            materials,
            Section(
                "Water tests",
                ["Parameter", "Measured", "Limits", "Result", "Remarks"],
                checks,
                empty="No water tests recorded.",
            ),
        ]

    def inline_forms(self):
        """Mark the bottles made on this page, not on another screen."""
        b = self.object
        if b.status != BatchStatus.PLANNED or not self.request.user.has_perm(
            "production.change_productionbatch"
        ):
            return []
        form = CompleteBatchForm(
            batch=b, parameters=QualityParameter.objects.filter(active=True), auto_id="make_%s"
        )
        return [
            InlineForm(
                "Mark bottles made",
                "Saving takes the materials out of Material in godown and puts the good bottles into "
                "Inventory by itself. Nothing needs to be added by hand.",
                form,
                reverse("production:batch_complete", args=[b.pk]),
                "production/_complete_fields.html",
                "Mark bottles made",
                css_id="mark-made",
            )
        ]

    def document_actions(self):
        b, user, actions = self.object, self.request.user, []
        if b.status == BatchStatus.PLANNED and user.has_perm("production.change_productionbatch"):
            if self.short_materials() and user.has_perm("purchases.add_purchaseorder"):
                actions.append(
                    Action(
                        "Order material",
                        reverse("purchases:purchase_create"),
                        method="get",
                        style="outline",
                    )
                )
            actions.append(
                Action(
                    "Cancel plan",
                    reverse("production:batch_cancel", args=[b.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for cancelling",
                )
            )
        return actions


class CompleteBatchView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "production.change_productionbatch"
    template_name = "production/complete.html"

    def setup_batch(self, pk):
        self.batch = get_object_or_404(
            ProductionBatch.objects.select_related("product_variant__product"), pk=pk
        )

    def make_form(self):
        data = self.request.POST if self.request.method == "POST" else None
        return CompleteBatchForm(
            data, batch=self.batch, parameters=QualityParameter.objects.filter(active=True)
        )

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "batch": self.batch,
                "nav_key": "batches",
                "detail_url": reverse("production:batch_detail", args=[self.batch.pk]),
                "next_url": next_url(self.request),
            },
            status=status,
        )

    def get(self, request, pk):
        self.setup_batch(pk)
        if self.batch.status != BatchStatus.PLANNED:
            messages.error(
                request,
                f"The bottles for plan {self.batch.batch_number} are already saved, "
                "or the plan was cancelled.",
            )
            return HttpResponseRedirect(reverse("production:batch_detail", args=[self.batch.pk]))
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.setup_batch(pk)
        form = self.make_form()
        if not form.is_valid():
            # A material warning is not a bad request: the page asks the user to tick and send again.
            return self.render_form(form, status=200 if form.needs_confirmation else 400)
        data = form.cleaned_data
        try:
            batch = complete_batch(
                self.batch,
                actual_qty=data["actual_qty"],
                accepted_qty=data["accepted_qty"],
                rejected_qty=data["rejected_qty"],
                consumption=form.consumption(),
                checks=[CheckEntry(p, value, remarks) for p, value, remarks in form.measurements()],
                user=request.user,
                completion_key=data["completion_key"],
                shortfall_reason=data["shortfall_reason"],
                shortfall_note=data["shortfall_note"],
                request=request,
            )
        except ProductionError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Bottles saved and added to inventory ({batch.batch_number}).")
        return HttpResponseRedirect(next_url(request) or reverse("production:batch_detail", args=[batch.pk]))


class CancelBatchView(DocumentActionView):
    model = ProductionBatch
    permission_required = "production.change_productionbatch"
    errors = (ProductionError,)
    success_message = "Plan {document.batch_number} cancelled."
    detail_url_name = "production:batch_detail"

    def perform(self, document, reason):
        return cancel_batch(document, user=self.request.user, reason=reason, request=self.request)
