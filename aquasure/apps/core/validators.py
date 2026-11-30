"""Validators shared across apps."""

from django.core.validators import RegexValidator

phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9 \-]{6,18}$",
    message="Enter a valid phone number, for example 0300 1234567 or +92 300 1234567.",
)

code_validator = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9-]{1,29}$",
    message="Use 2 to 30 letters, digits, or hyphens, starting with a letter or digit.",
)

barcode_validator = RegexValidator(
    regex=r"^[0-9]{8,14}$",
    message="A barcode is 8 to 14 digits.",
)
