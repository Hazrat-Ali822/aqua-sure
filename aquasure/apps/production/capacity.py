"""How many bottles can be made from the material free in one godown (read only).

Free material is what is on hand minus the material already planned for batches in that godown that
are still Planned, so bottles already planned are not counted twice. Each product is worked out as
if all the free material went to that product.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum

from apps.catalog.models import ProductVariant
from apps.core.numbers import ZERO
from apps.inventory.models import StockBalance, Warehouse

from .models import BatchStatus, ProductionConsumption, Recipe, RecipeItem, RecipeStatus

HUNDRED = Decimal("100")


@dataclass(frozen=True)
class CapacityLine:
    variant: ProductVariant
    can_make: int | None  # None: no approved recipe is in effect
    limited_by: object | None  # the RawMaterial that runs out first


def production_capacity(warehouse: Warehouse, on_date: date) -> list[CapacityLine]:
    """One line per active product variant, sorted by product name. Five queries, whatever the size."""
    variants = list(
        ProductVariant.objects.filter(active=True, product__active=True)
        .select_related("product", "capacity_unit")
        .order_by("product__name", "capacity_value", "sku")
    )
    # Same rule as services.effective_recipe, for all variants at once.
    recipes: dict[int, Recipe] = {}
    for recipe in (
        Recipe.objects.filter(
            product_variant__in=variants, status=RecipeStatus.APPROVED, effective_from__lte=on_date
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date))
        .order_by("-effective_from")
    ):
        recipes.setdefault(recipe.product_variant_id, recipe)

    items = defaultdict(list)
    for item in RecipeItem.objects.filter(recipe__in=recipes.values()).select_related("raw_material"):
        items[item.recipe_id].append(item)

    on_hand = dict(
        StockBalance.objects.filter(warehouse=warehouse, raw_material__isnull=False).values_list(
            "raw_material_id", "quantity_on_hand"
        )
    )
    planned = dict(
        ProductionConsumption.objects.filter(batch__warehouse=warehouse, batch__status=BatchStatus.PLANNED)
        .values("raw_material_id")
        .annotate(total=Sum("planned_qty"))
        .values_list("raw_material_id", "total")
    )

    lines = []
    for variant in variants:
        recipe = recipes.get(variant.pk)
        recipe_items = items.get(recipe.pk) if recipe else None
        if not recipe_items:
            lines.append(CapacityLine(variant, None, None))
            continue
        best: int | None = None
        limiting = None
        for item in recipe_items:
            free = max(
                on_hand.get(item.raw_material_id, ZERO) - planned.get(item.raw_material_id, ZERO), ZERO
            )
            per_bottle = item.quantity_required * (1 + item.wastage_percent / HUNDRED) / recipe.output_qty
            possible = int(free // per_bottle)
            if best is None or possible < best:
                best, limiting = possible, item.raw_material
        lines.append(CapacityLine(variant, best, limiting))
    return lines
