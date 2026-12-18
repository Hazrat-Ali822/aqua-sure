from django.db.models import Prefetch, Q
from django.utils import timezone

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
)
from apps.core.suggestions import standard_and_used

from .forms import (
    ContainerTypeForm,
    ProductCategoryForm,
    ProductForm,
    ProductPriceForm,
    UnitConversionForm,
    UnitForm,
    VariantFormSet,
)
from .models import (
    PACKAGING_TYPES,
    ContainerType,
    PriceType,
    Product,
    ProductCategory,
    ProductPrice,
    ProductVariant,
    Unit,
    UnitConversion,
    plain_number,
)

SETTINGS_LINKS = (
    ("Categories", "catalog:category_list", "catalog.view_productcategory"),
    ("Units", "catalog:unit_list", "catalog.view_unit"),
    ("Convert units", "catalog:conversion_list", "catalog.view_unitconversion"),
    ("Returnable bottles", "catalog:container_type_list", "catalog.view_containertype"),
)


BACK_TO_PRODUCTS = ("Products", "catalog:product_list", "catalog.view_product")


class CatalogViewMixin:
    url_namespace = "catalog"
    nav_key = "products"


# ---- Units -----------------------------------------------------------------


class UnitViewMixin(CatalogViewMixin):
    model = Unit
    form_class = UnitForm
    url_prefix = "unit"


class UnitListView(UnitViewMixin, RecordListView):
    back_link = BACK_TO_PRODUCTS
    columns = (
        Column("Name", "name"),
        Column("Symbol", "symbol"),
        Column("Type", "get_unit_type_display"),
        Column("Decimal places", "decimal_places"),
        Column("Active", "active"),
    )
    search_fields = ("name", "symbol")
    filters = (ACTIVE_FILTER,)


class UnitCreateView(UnitViewMixin, RecordCreateView):
    pass


class UnitUpdateView(UnitViewMixin, RecordUpdateView):
    pass


# ---- Unit conversions ------------------------------------------------------


class ConversionViewMixin(CatalogViewMixin):
    model = UnitConversion
    form_class = UnitConversionForm
    url_prefix = "conversion"


class ConversionListView(ConversionViewMixin, RecordListView):
    title = "Convert units"
    add_label = "New conversion"
    empty_name = "conversions"
    back_link = BACK_TO_PRODUCTS
    description = "Tells the system how one unit turns into another, for example 1 kg = 1000 g."
    columns = (Column("Conversion", str), Column("Type", "from_unit.get_unit_type_display"))
    select_related = ("from_unit", "to_unit")


class ConversionCreateView(ConversionViewMixin, RecordCreateView):
    pass


class ConversionUpdateView(ConversionViewMixin, RecordUpdateView):
    pass


# ---- Product categories ----------------------------------------------------


class CategoryViewMixin(CatalogViewMixin):
    model = ProductCategory
    form_class = ProductCategoryForm
    url_prefix = "category"


class CategoryListView(CategoryViewMixin, RecordListView):
    back_link = BACK_TO_PRODUCTS
    columns = (Column("Name", "name"), Column("Parent", "parent"), Column("Active", "active"))
    search_fields = ("name",)
    select_related = ("parent",)
    filters = (ACTIVE_FILTER,)


class CategoryCreateView(CategoryViewMixin, RecordCreateView):
    pass


class CategoryUpdateView(CategoryViewMixin, RecordUpdateView):
    pass


# ---- Returnable container types ---------------------------------------------


class ContainerTypeViewMixin(CatalogViewMixin):
    model = ContainerType
    form_class = ContainerTypeForm
    url_prefix = "container_type"
    record_name = "returnable bottle"


class ContainerTypeListView(ContainerTypeViewMixin, RecordListView):
    title = "Returnable bottles"
    add_label = "New returnable bottle"
    back_link = BACK_TO_PRODUCTS
    description = (
        "Returnable containers such as the 19 L bottle. Each returnable size names its container type."
    )
    columns = (Column("Code", "code"), Column("Name", "name"), Column("Active", "active"))
    search_fields = ("code", "name")
    filters = (ACTIVE_FILTER,)


class ContainerTypeCreateView(ContainerTypeViewMixin, RecordCreateView):
    pass


class ContainerTypeUpdateView(ContainerTypeViewMixin, RecordUpdateView):
    pass


# ---- Products and variants ---------------------------------------------------


class ProductViewMixin(CatalogViewMixin):
    model = Product
    form_class = ProductForm
    url_prefix = "product"
    formset_class = VariantFormSet
    formset_title = "Sizes and packaging (variants)"
    formset_item_name = "variant"

    def suggestions(self):
        # The packaging box is in the size rows, not in the product's own form.
        packaging = standard_and_used(PACKAGING_TYPES, ProductVariant.objects.all(), "packaging_type")
        return {**super().suggestions(), "packaging-types": packaging}


def sizes_and_rates(product) -> str:
    """Each active size with today's retail rate, for example "1 L: PKR 60.00, 19 L: PKR 250.00"."""
    parts = []
    for size in product.sizes_now:
        label = f"{plain_number(size.capacity_value)} {size.capacity_unit.symbol}"
        rate = money(size.retail_now[0].unit_price) if size.retail_now else "no rate yet"
        parts.append(f"{label}: {rate}")
    return ", ".join(parts) or "No sizes"


class ProductListView(ProductViewMixin, RecordListView):
    related_links = SETTINGS_LINKS
    description = (
        "Your products and their sizes. Make a product inactive instead of deleting it, so its history stays."
    )
    columns = (
        Column("Code", "product_code"),
        Column("Name", "name"),
        Column("Category", "category"),
        Column("Sizes and retail rate", sizes_and_rates),
        Column("Active", "active"),
    )
    search_fields = ("product_code", "name", "variants__sku")
    select_related = ("category",)
    filters = (ACTIVE_FILTER,)

    def get_queryset(self):
        today = timezone.localdate()
        rates = ProductPrice.objects.filter(price_type=PriceType.RETAIL, effective_from__lte=today).filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=today)
        )
        sizes = ProductVariant.objects.filter(active=True).select_related("capacity_unit")
        sizes = sizes.prefetch_related(
            Prefetch("prices", queryset=rates.order_by("-effective_from"), to_attr="retail_now")
        )
        sizes_now = Prefetch("variants", queryset=sizes, to_attr="sizes_now")
        # distinct: searching by size code joins the sizes, which would repeat a product.
        return super().get_queryset().prefetch_related(sizes_now).distinct()


class ProductCreateView(ProductViewMixin, RecordCreateView):
    pass


class ProductUpdateView(ProductViewMixin, RecordUpdateView):
    pass


# ---- Prices ----------------------------------------------------------------


def price_status(price: ProductPrice) -> str:
    today = timezone.localdate()
    if price.effective_from > today:
        return "Scheduled"
    if price.effective_to is not None and price.effective_to < today:
        return "Ended"
    return "Current"


class PeriodFilter(ListFilter):
    """Current/scheduled/ended relative to today; evaluated per request."""

    def apply(self, queryset, params):
        today = timezone.localdate()
        selected = self.selected(params)
        if selected == "current":
            return queryset.filter(effective_from__lte=today).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=today)
            )
        if selected == "scheduled":
            return queryset.filter(effective_from__gt=today)
        if selected == "ended":
            return queryset.filter(effective_to__lt=today)
        return queryset


class PriceViewMixin(CatalogViewMixin):
    model = ProductPrice
    form_class = ProductPriceForm
    url_prefix = "price"
    nav_key = "prices"
    add_links = {"customer": ("customers:customer_create", "Add a new customer")}


class PriceListView(PriceViewMixin, RecordListView):
    title = "Prices"
    description = "Selling prices and the date each one starts. A sale uses the price in effect on its date."
    columns = (
        Column("Size", "product_variant"),
        Column("Price type", "get_price_type_display"),
        Column("Customer", "customer"),
        Column("Unit price", "unit_price", money),
        Column("From", "effective_from"),
        Column("To", "effective_to"),
        Column("Status", price_status),
    )
    search_fields = ("product_variant__sku", "product_variant__product__name", "customer__name")
    select_related = ("product_variant__product", "product_variant__capacity_unit", "customer")
    filters = (
        PeriodFilter(
            name="period",
            label="Period",
            options=(("current", "Current"), ("scheduled", "Scheduled"), ("ended", "Ended"), ("all", "All")),
            default="current",
        ),
        ListFilter(
            name="type",
            label="Price type",
            options=(("", "All types"), *PriceType.choices),
            lookups={value: Q(price_type=value) for value in PriceType.values},
        ),
    )


class PriceCreateView(PriceViewMixin, RecordCreateView):
    pass


class PriceUpdateView(PriceViewMixin, RecordUpdateView):
    pass
