"""Customer master and delivery addresses (SRS FR-030, ERD 4.7).

Opening balances are not stored here: they will be entered as an opening journal with the
accounting module (Sprint 5) so every balance stays journal-backed.
"""

from decimal import Decimal

from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q

from apps.catalog.models import PriceType
from apps.core.fields import MONEY, NON_NEGATIVE, CodeField
from apps.core.models import TimeStampedModel
from apps.core.validators import phone_validator

MAX_PAYMENT_TERMS_DAYS = 365
# The general price lists a customer can be on. Customer-specific prices are found separately.
CUSTOMER_PRICE_TYPES = [(value, label) for value, label in PriceType.choices if value != PriceType.CUSTOMER]


class CustomerType(models.TextChoices):
    HOUSEHOLD = "household", "Household"
    BUSINESS = "business", "Office or business"
    RETAILER = "retailer", "Retailer"
    DISTRIBUTOR = "distributor", "Distributor"
    WALK_IN = "walk_in", "Walk-in (unregistered)"
    OTHER = "other", "Other"


class Customer(TimeStampedModel):
    customer_code = CodeField()
    name = models.CharField(max_length=120)
    customer_type = models.CharField(
        max_length=20, choices=CustomerType.choices, default=CustomerType.HOUSEHOLD
    )
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)
    credit_limit = models.DecimalField(
        **MONEY,
        default=Decimal("0"),
        validators=NON_NEGATIVE,
        help_text="Maximum unpaid balance in PKR. 0 means cash only.",
    )
    payment_terms_days = models.PositiveSmallIntegerField(
        "payment terms (days)",
        default=0,
        validators=[MaxValueValidator(MAX_PAYMENT_TERMS_DAYS)],
        help_text="Days allowed to pay an invoice. 0 means payment on delivery.",
    )
    price_type = models.CharField(
        "price list",
        max_length=20,
        choices=CUSTOMER_PRICE_TYPES,
        default=PriceType.RETAIL,
        help_text="The general price that applies. A customer-specific price, where one is set, always wins.",
    )
    assigned_salesman = models.ForeignKey(
        "employees.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assigned_customers",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(credit_limit__gte=0), name="customers_credit_limit_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(payment_terms_days__lte=MAX_PAYMENT_TERMS_DAYS), name="customers_terms_max"
            ),
            models.CheckConstraint(
                condition=Q(customer_type__in=CustomerType.values), name="customers_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(price_type__in=[value for value, _ in CUSTOMER_PRICE_TYPES]),
                name="customers_price_type_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.customer_code})"


class CustomerAddress(TimeStampedModel):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=40, help_text="For example Home, Office, Shop.")
    address = models.CharField(max_length=255)
    area = models.CharField(max_length=80, blank=True)
    city = models.CharField(max_length=80, blank=True)
    is_default = models.BooleanField("default delivery address", default=False)

    class Meta:
        ordering = ["-is_default", "label"]
        verbose_name_plural = "customer addresses"
        constraints = [
            models.UniqueConstraint(
                fields=["customer"],
                condition=Q(is_default=True),
                name="customers_one_default_address",
                violation_error_message="A customer can have only one default address.",
            )
        ]

    def __str__(self) -> str:
        return f"{self.label}: {self.address}"
