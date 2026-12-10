"""Product catalogue: units, products, variants and effective-dated prices (SRS 5.2, ERD 4.3)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from apps.core.fields import MONEY, NON_NEGATIVE, QUANTITY, CodeField
from apps.core.formats import show_date
from apps.core.models import TimeStampedModel
from apps.core.validators import barcode_validator

MAX_UNIT_DECIMAL_PLACES = 6
MAX_CATEGORY_DEPTH = 10


def plain_number(value: Decimal) -> str:
    """19.000 -> '19', 1.500 -> '1.5' (no exponent notation)."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class UnitType(models.TextChoices):
    VOLUME = "volume", "Volume"
    MASS = "mass", "Mass"
    COUNT = "count", "Count"
    LENGTH = "length", "Length"


class Unit(TimeStampedModel):
    name = models.CharField(max_length=50, unique=True)
    symbol = models.CharField(max_length=12, unique=True)
    unit_type = models.CharField(max_length=20, choices=UnitType.choices)
    decimal_places = models.PositiveSmallIntegerField(
        default=0,
        validators=[MaxValueValidator(MAX_UNIT_DECIMAL_PLACES)],
        help_text="How many decimal places quantities in this unit may use.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["unit_type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(decimal_places__lte=MAX_UNIT_DECIMAL_PLACES),
                name="catalog_unit_decimal_places_max",
            ),
            models.CheckConstraint(
                condition=Q(unit_type__in=UnitType.values), name="catalog_unit_type_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.symbol})"


class UnitConversion(TimeStampedModel):
    """1 ``from_unit`` = ``factor`` ``to_unit``. Only one direction is stored; the reverse is implied."""

    from_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="conversions_from")
    to_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="conversions_to")
    factor = models.DecimalField(
        max_digits=18, decimal_places=8, validators=[MinValueValidator(Decimal("0.00000001"))]
    )

    class Meta:
        ordering = ["from_unit__name", "to_unit__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["from_unit", "to_unit"],
                name="catalog_unitconversion_unique_pair",
                violation_error_message="A conversion between these units already exists.",
            ),
            models.CheckConstraint(condition=Q(factor__gt=0), name="catalog_unitconversion_factor_positive"),
            models.CheckConstraint(
                condition=~Q(from_unit=F("to_unit")), name="catalog_unitconversion_distinct_units"
            ),
        ]

    def __str__(self) -> str:
        return f"1 {self.from_unit.symbol} = {plain_number(self.factor)} {self.to_unit.symbol}"

    def clean(self):
        if not (self.from_unit_id and self.to_unit_id):
            return
        if self.from_unit_id == self.to_unit_id:
            raise ValidationError({"to_unit": "Choose a different unit to convert to."})
        if self.from_unit.unit_type != self.to_unit.unit_type:
            raise ValidationError(
                {"to_unit": "Units of different types (for example volume and mass) cannot be converted."}
            )
        reverse_exists = (
            UnitConversion.objects.filter(from_unit_id=self.to_unit_id, to_unit_id=self.from_unit_id)
            .exclude(pk=self.pk)
            .exists()
        )
        if reverse_exists:
            raise ValidationError("The reverse conversion already exists; it covers this direction too.")


class ProductCategory(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "product categories"

    def __str__(self) -> str:
        return self.name

    def clean(self):
        node, depth = self.parent, 0
        while node is not None:
            if node.pk == self.pk and self.pk is not None:
                raise ValidationError({"parent": "A category cannot be placed inside itself."})
            depth += 1
            if depth > MAX_CATEGORY_DEPTH:
                raise ValidationError({"parent": "Categories can be nested at most 10 levels deep."})
            node = node.parent


class Product(TimeStampedModel):
    """A product family, for example "AQUA SURE Drinking Water"; sizes are variants."""

    product_code = CodeField()
    name = models.CharField(max_length=120)
    category = models.ForeignKey(
        ProductCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="products"
    )
    description = models.TextField(max_length=2000, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class PackagingType(models.TextChoices):
    BOTTLE = "bottle", "Bottle"
    DISPENSER_BOTTLE = "dispenser_bottle", "Dispenser bottle"
    JUG = "jug", "Jug with handle"
    CARTON = "carton", "Carton or pack"
    OTHER = "other", "Other"


class ContainerType(TimeStampedModel):
    """A returnable container, for example the 19-litre bottle (FR-043 to FR-046, ERD 4.8).

    Customer holdings of each type are kept in the container ledger (``containers`` app),
    separate from water stock (BR-008). Containers are counted, not serialised.
    """

    code = CodeField()
    name = models.CharField(max_length=80, help_text="For example 19 L bottle.")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class ProductVariant(TimeStampedModel):
    """A sellable size/packaging of a product (FR-006, FR-007). Sizes are data, never hardcoded."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    sku = CodeField("SKU")
    barcode = models.CharField(
        max_length=14, null=True, blank=True, unique=True, validators=[barcode_validator]
    )
    capacity_value = models.DecimalField(**QUANTITY, validators=[MinValueValidator(Decimal("0.001"))])
    capacity_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    packaging_type = models.CharField(
        max_length=20, choices=PackagingType.choices, default=PackagingType.BOTTLE
    )
    is_returnable = models.BooleanField(
        "returnable container", default=False, help_text="Customers return the empty container for reuse."
    )
    container_type = models.ForeignKey(
        ContainerType,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="variants",
        help_text="The returnable container this size is filled in. Required for returnable sizes.",
    )
    min_stock = models.DecimalField(
        "minimum stock", **QUANTITY, default=Decimal("0"), validators=NON_NEGATIVE
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["product__name", "capacity_value"]
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity_value__gt=0), name="catalog_variant_capacity_positive"
            ),
            models.CheckConstraint(
                condition=Q(min_stock__gte=0), name="catalog_variant_min_stock_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(container_type__isnull=True) | Q(is_returnable=True),
                name="catalog_variant_container_only_if_returnable",
            ),
        ]

    def __str__(self) -> str:
        size = f"{plain_number(self.capacity_value)} {self.capacity_unit.symbol}"
        return f"{self.product.name} {size} ({self.sku})"

    def clean(self):
        if self.is_returnable and not self.container_type_id:
            raise ValidationError({"container_type": "Choose the container type of a returnable size."})
        if self.container_type_id and not self.is_returnable:
            raise ValidationError({"container_type": "Only returnable sizes have a container type."})


class PriceType(models.TextChoices):
    RETAIL = "retail", "Retail"
    WHOLESALE = "wholesale", "Wholesale"
    DISTRIBUTOR = "distributor", "Distributor"
    CUSTOMER = "customer", "Customer-specific"


class ProductPrice(TimeStampedModel):
    """An effective-dated selling price (FR-009). ``effective_to`` is inclusive; empty means open-ended.

    Periods for the same variant, price type and customer may not overlap. The form and model
    validation check this; on PostgreSQL an exclusion constraint also enforces it.
    """

    product_variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="prices")
    price_type = models.CharField(max_length=20, choices=PriceType.choices)
    customer = models.ForeignKey(
        "customers.Customer",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="special_prices",
        help_text="Only for customer-specific prices.",
    )
    unit_price = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.01"))])
    effective_from = models.DateField()
    effective_to = models.DateField(
        null=True, blank=True, help_text="Last day the price applies. Leave empty if open-ended."
    )

    class Meta:
        ordering = ["product_variant__product__name", "product_variant__sku", "price_type", "-effective_from"]
        indexes = [
            models.Index(
                fields=["product_variant", "price_type", "effective_from"], name="catalog_price_lookup_idx"
            )
        ]
        constraints = [
            models.CheckConstraint(condition=Q(unit_price__gt=0), name="catalog_price_positive"),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="catalog_price_period_valid",
            ),
            models.CheckConstraint(
                condition=(Q(price_type=PriceType.CUSTOMER) & Q(customer__isnull=False))
                | (~Q(price_type=PriceType.CUSTOMER) & Q(customer__isnull=True)),
                name="catalog_price_customer_scope",
            ),
        ]

    def __str__(self) -> str:
        price_type = self.get_price_type_display()
        return f"{self.product_variant.sku} {price_type} from {show_date(self.effective_from)}"

    def overlapping_prices(self):
        """Other prices in the same scope whose period intersects this one."""
        queryset = ProductPrice.objects.filter(
            product_variant_id=self.product_variant_id,
            price_type=self.price_type,
            customer_id=self.customer_id,
        ).exclude(pk=self.pk)
        queryset = queryset.filter(Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from))
        if self.effective_to is not None:
            queryset = queryset.filter(effective_from__lte=self.effective_to)
        return queryset

    def clean(self):
        errors = {}
        if self.price_type == PriceType.CUSTOMER and not self.customer_id:
            errors["customer"] = "Choose the customer for a customer-specific price."
        if self.price_type and self.price_type != PriceType.CUSTOMER and self.customer_id:
            errors["customer"] = "Only customer-specific prices name a customer."
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            errors["effective_to"] = "The end date cannot be before the start date."
        if errors:
            raise ValidationError(errors)
        if self.product_variant_id and self.price_type and self.effective_from:
            clash = self.overlapping_prices().first()
            if clash is not None:
                end = show_date(clash.effective_to) if clash.effective_to else "open-ended"
                raise ValidationError(
                    f"This period overlaps an existing {clash.get_price_type_display().lower()} price "
                    f"(PKR {clash.unit_price:,.2f}, {show_date(clash.effective_from)} to {end}). "
                    "End the existing price first."
                )
