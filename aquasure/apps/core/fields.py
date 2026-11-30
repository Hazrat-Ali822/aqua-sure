"""Model fields and numeric conventions shared by domain apps."""

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from .validators import code_validator

# PKR amounts: two decimal places (SRS FR-064, PKR only).
MONEY = {"max_digits": 14, "decimal_places": 2}
# Stock and capacity quantities: three decimal places covers litres, kilograms and counts.
QUANTITY = {"max_digits": 14, "decimal_places": 3}
# Unit costs: four decimal places so many cheap units (caps, labels) still total correctly.
UNIT_COST = {"max_digits": 16, "decimal_places": 4}
NON_NEGATIVE = [MinValueValidator(Decimal("0"))]


def normalize_code(value):
    if isinstance(value, str):
        return value.strip().upper()
    return value


class CodeField(models.CharField):
    """A unique business code (customer code, SKU, registration number), stored upper-case.

    Normalising to upper case makes uniqueness case-insensitive without a functional index.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 30)
        kwargs.setdefault("unique", True)
        kwargs.setdefault("validators", [code_validator])
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if kwargs.get("validators") == [code_validator]:
            del kwargs["validators"]
        # Always record uniqueness: this field defaults to unique, unlike CharField, so an
        # omitted value would be re-read as unique=True when migrations load.
        kwargs["unique"] = self._unique
        return name, path, args, kwargs

    def to_python(self, value):
        return normalize_code(super().to_python(value))

    def pre_save(self, model_instance, add):
        value = normalize_code(getattr(model_instance, self.attname))
        setattr(model_instance, self.attname, value)
        return value
