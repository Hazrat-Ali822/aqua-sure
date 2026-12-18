"""Supplier master (SRS FR-011, ERD 4.4).

Opening balances are entered as an opening journal with the accounting module (Sprint 5),
so they are not stored on the supplier record.
"""

from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q

from apps.core.fields import CodeField
from apps.core.models import TimeStampedModel
from apps.core.validators import phone_validator

MAX_PAYMENT_TERMS_DAYS = 365


class Supplier(TimeStampedModel):
    supplier_code = CodeField()
    name = models.CharField(max_length=120)
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    tax_number = models.CharField("tax number (NTN/STRN)", max_length=40, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(
        "payment terms (days)", default=0, validators=[MaxValueValidator(MAX_PAYMENT_TERMS_DAYS)]
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(payment_terms_days__lte=MAX_PAYMENT_TERMS_DAYS), name="suppliers_terms_max"
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.supplier_code})"


class SupplierContact(TimeStampedModel):
    """Another person to call at a supplier, besides the main contact kept on the supplier itself."""

    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=80, blank=True, help_text="For example Label incharge, Accounts.")
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.role})" if self.role else self.name
