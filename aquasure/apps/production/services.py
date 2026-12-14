"""Recipe approval and the production-to-stock workflow (SRS workflow 6.2, AT-02).

Batch cost is the actual material cost (weighted average at issue). Manufacturing overhead is
excluded until the owner and accountant decide how to allocate it (SRS section 11). The cost of
rejected units is carried by the accepted units.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.accounting.posting import post_production_batch
from apps.accounting.services import AccountingError
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.formats import show_date
from apps.core.models import next_document_number
from apps.core.numbers import ZERO, is_whole, round_cost, round_money, round_quantity
from apps.inventory.models import MovementType, Warehouse
from apps.inventory.services import StockError, StockLine, post_movement

from .models import (
    BatchStatus,
    ProductionBatch,
    ProductionConsumption,
    QualityCheck,
    QualityParameter,
    Recipe,
    RecipeItem,
    RecipeStatus,
)

BATCH_PREFIX = "PB"
HUNDRED = Decimal("100")


class ProductionError(Exception):
    """A production action that breaks a business rule; nothing is saved."""


# ---- Recipes ------------------------------------------------------------------------------------


def assign_recipe_version(recipe: Recipe) -> None:
    """Number a new recipe as the next version of its variant and code.

    Two drafts numbered at the same moment collide on the unique (variant, code, version)
    constraint, so one save fails cleanly instead of duplicating a version.
    """
    if recipe.version:
        return
    latest = Recipe.objects.filter(
        product_variant=recipe.product_variant, recipe_code=recipe.recipe_code.strip().upper()
    ).aggregate(latest=Max("version"))["latest"]
    recipe.version = (latest or 0) + 1


def effective_recipe(variant, on_date: date) -> Recipe | None:
    """The approved recipe in effect for ``variant`` on ``on_date`` (FR-018)."""
    return (
        Recipe.objects.filter(
            product_variant=variant, status=RecipeStatus.APPROVED, effective_from__lte=on_date
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date))
        .order_by("-effective_from")
        .first()
    )


@transaction.atomic
def approve_recipe(recipe: Recipe, *, user, request=None) -> Recipe:
    """Approve a draft. An approved recipe already in effect is ended the day before this one starts."""
    recipe = Recipe.objects.select_for_update().get(pk=recipe.pk)
    if recipe.status != RecipeStatus.DRAFT:
        raise ProductionError("Only draft recipes can be approved.")
    if not recipe.items.exists():
        raise ProductionError("Add at least one material before approving.")
    others = Recipe.objects.select_for_update().filter(
        product_variant=recipe.product_variant, status=RecipeStatus.APPROVED
    )
    later = others.filter(effective_from__gte=recipe.effective_from).first()
    if later is not None:
        raise ProductionError(
            f"{later} starts on {show_date(later.effective_from)}, on or after this recipe. "
            "Choose a later start date for this recipe."
        )
    superseded = others.filter(Q(effective_to__isnull=True) | Q(effective_to__gte=recipe.effective_from))
    for old in superseded:
        old.effective_to = recipe.effective_from - timedelta(days=1)
        old.save(update_fields=["effective_to", "updated_at"])
        record_event(
            AuditEvent.Action.RECORD_UPDATED,
            actor=user,
            request=request,
            obj=old,
            details={
                "changes": {"effective_to": ["", f"{old.effective_to:%Y-%m-%d}"]},
                "superseded_by": str(recipe),
            },
        )
    recipe.status = RecipeStatus.APPROVED
    recipe.approved_by = user
    recipe.approved_at = timezone.now()
    recipe.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    record_event(AuditEvent.Action.RECORD_APPROVED, actor=user, request=request, obj=recipe)
    return recipe


@transaction.atomic
def new_recipe_version(recipe: Recipe, *, user, request=None) -> Recipe:
    """Copy a recipe and its materials into a new draft version."""
    draft = Recipe(
        product_variant=recipe.product_variant,
        recipe_code=recipe.recipe_code,
        output_qty=recipe.output_qty,
        effective_from=max(timezone.localdate(), recipe.effective_from + timedelta(days=1)),
        notes=recipe.notes,
    )
    assign_recipe_version(draft)
    draft.save()
    RecipeItem.objects.bulk_create(
        RecipeItem(
            recipe=draft,
            raw_material=item.raw_material,
            quantity_required=item.quantity_required,
            wastage_percent=item.wastage_percent,
        )
        for item in recipe.items.all()
    )
    record_event(
        AuditEvent.Action.RECORD_CREATED,
        actor=user,
        request=request,
        obj=draft,
        details={"copied_from": str(recipe)},
    )
    return draft


# ---- Batches -------------------------------------------------------------------------------------


@transaction.atomic
def plan_batch(
    *,
    product_variant,
    warehouse: Warehouse,
    production_date: date,
    planned_qty: Decimal,
    user,
    supervisor=None,
    notes: str = "",
    request=None,
) -> ProductionBatch:
    """Create a batch on the recipe in effect on ``production_date`` and plan its materials."""
    if not is_whole(planned_qty):
        raise ProductionError("Bottles to make must be a whole number.")
    recipe = effective_recipe(product_variant, production_date)
    if recipe is None:
        raise ProductionError(
            f"No approved recipe for {product_variant} is in effect on {show_date(production_date)}."
        )
    batch = ProductionBatch.objects.create(
        batch_number=next_document_number(BATCH_PREFIX),
        product_variant=product_variant,
        recipe=recipe,
        warehouse=warehouse,
        production_date=production_date,
        planned_qty=planned_qty,
        supervisor=supervisor,
        notes=notes,
        created_by=user,
    )
    scale = planned_qty / recipe.output_qty
    ProductionConsumption.objects.bulk_create(
        ProductionConsumption(
            batch=batch,
            raw_material=item.raw_material,
            planned_qty=round_quantity(item.quantity_required * scale * (1 + item.wastage_percent / HUNDRED)),
        )
        for item in recipe.items.select_related("raw_material")
    )
    record_event(
        AuditEvent.Action.RECORD_CREATED,
        actor=user,
        request=request,
        obj=batch,
        details={"recipe": str(recipe), "planned_qty": str(planned_qty)},
    )
    return batch


@dataclass(frozen=True)
class CheckEntry:
    parameter: QualityParameter
    measured_value: Decimal
    remarks: str = ""


@transaction.atomic
def complete_batch(
    batch: ProductionBatch,
    *,
    actual_qty: Decimal,
    accepted_qty: Decimal,
    rejected_qty: Decimal,
    consumption: dict[int, Decimal],
    checks: list[CheckEntry],
    user,
    completion_key: uuid.UUID,
    shortfall_reason: str = "",
    shortfall_note: str = "",
    request=None,
) -> ProductionBatch:
    """Post actual consumption and accepted output (FR-017 to FR-020).

    ``consumption`` maps raw-material ids to the quantity actually used. Re-submitting the same
    ``completion_key`` returns the batch without posting again.
    """
    batch = ProductionBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.completion_key == completion_key and batch.status == BatchStatus.COMPLETED:
        return batch
    if batch.status != BatchStatus.PLANNED:
        raise ProductionError(
            f"Only planned batches can be completed; this one is {batch.get_status_display()}."
        )

    actual, accepted, rejected = (round_quantity(v) for v in (actual_qty, accepted_qty, rejected_qty))
    if not all(is_whole(v) for v in (actual, accepted, rejected)):
        raise ProductionError("Bottles made, good and bad must be whole numbers.")
    if actual <= 0:
        raise ProductionError("Enter the actual output of the batch.")
    if accepted < 0 or rejected < 0 or accepted + rejected != actual:
        raise ProductionError("Accepted plus rejected output must equal the actual output.")

    if actual >= batch.planned_qty:
        shortfall_reason = shortfall_note = ""
    elif shortfall_reason and shortfall_reason not in ProductionBatch.ShortfallReason.values:
        raise ProductionError("Choose why fewer bottles were made.")
    note_limit = ProductionBatch._meta.get_field("shortfall_note").max_length
    if len(shortfall_note.strip()) > note_limit:
        raise ProductionError(f"Keep the note under {note_limit} characters.")

    rows = {row.raw_material_id: row for row in batch.consumptions.select_related("raw_material")}
    unknown = set(consumption) - set(rows)
    if unknown:
        raise ProductionError("Consumption includes a material that is not in this batch's recipe.")
    used = {material_id: round_quantity(consumption.get(material_id, ZERO)) for material_id in rows}
    if any(qty < 0 for qty in used.values()):
        raise ProductionError("Consumed quantities cannot be negative.")
    if not any(qty > 0 for qty in used.values()):
        raise ProductionError("Enter the materials actually consumed.")

    try:
        consumption_movement = post_movement(
            movement_type=MovementType.PRODUCTION_CONSUMPTION,
            warehouse=batch.warehouse,
            lines=[
                StockLine(item=rows[mid].raw_material, qty_out=qty) for mid, qty in used.items() if qty > 0
            ],
            user=user,
            movement_date=batch.production_date,
            source=batch,
            source_number=batch.batch_number,
        )
    except StockError as exc:
        raise ProductionError(str(exc)) from exc

    issued = {line.raw_material_id: line for line in consumption_movement.lines.all()}
    material_cost = ZERO
    for material_id, row in rows.items():
        line = issued.get(material_id)
        row.actual_qty = used[material_id]
        row.unit_cost = line.unit_cost if line else ZERO
        row.total_cost = line.total_cost if line else ZERO
        material_cost += row.total_cost
        row.save(update_fields=["actual_qty", "unit_cost", "total_cost"])

    unit_cost = round_cost(material_cost / accepted) if accepted > 0 else None
    output_movement = None
    if accepted > 0:
        try:
            output_movement = post_movement(
                movement_type=MovementType.PRODUCTION_OUTPUT,
                warehouse=batch.warehouse,
                # The exact material cost enters stock; the rounded unit cost is for display.
                lines=[StockLine(item=batch.product_variant, qty_in=accepted, total_cost=material_cost)],
                user=user,
                movement_date=batch.production_date,
                source=batch,
                source_number=batch.batch_number,
            )
        except StockError as exc:
            raise ProductionError(str(exc)) from exc
    try:
        post_production_batch(batch, consumption_movement, output_movement, user=user)
    except AccountingError as exc:
        raise ProductionError(str(exc)) from exc

    now = timezone.now()
    QualityCheck.objects.bulk_create(
        QualityCheck(
            batch=batch,
            parameter=entry.parameter,
            parameter_name=entry.parameter.name,
            unit=entry.parameter.unit,
            min_value=entry.parameter.min_value,
            max_value=entry.parameter.max_value,
            measured_value=entry.measured_value,
            result=QualityCheck.evaluate(entry.parameter, entry.measured_value),
            checked_by=user,
            checked_at=now,
            remarks=entry.remarks,
        )
        for entry in checks
    )

    batch.actual_qty, batch.accepted_qty, batch.rejected_qty = actual, accepted, rejected
    batch.material_cost = round_money(material_cost)
    batch.unit_cost = unit_cost
    batch.status = BatchStatus.COMPLETED
    batch.completed_at = now
    batch.completed_by = user
    batch.completion_key = completion_key
    batch.shortfall_reason = shortfall_reason
    batch.shortfall_note = shortfall_note.strip()
    batch.save()
    record_event(
        AuditEvent.Action.RECORD_POSTED,
        actor=user,
        request=request,
        obj=batch,
        details={
            "accepted": str(accepted),
            "rejected": str(rejected),
            "material_cost": str(batch.material_cost),
            "shortfall_reason": batch.shortfall_reason,
            "shortfall_note": batch.shortfall_note,
        },
    )
    return batch


@transaction.atomic
def cancel_batch(batch: ProductionBatch, *, user, reason: str, request=None) -> ProductionBatch:
    batch = ProductionBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.status != BatchStatus.PLANNED:
        raise ProductionError("Only planned batches can be cancelled.")
    if not reason.strip():
        raise ProductionError("Give a reason for cancelling.")
    batch.status = BatchStatus.CANCELLED
    batch.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.Action.RECORD_CANCELLED, actor=user, request=request, obj=batch, details={"reason": reason}
    )
    return batch
