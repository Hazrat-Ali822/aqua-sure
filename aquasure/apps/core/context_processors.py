"""Template context shared by every page."""

from django.conf import settings
from django.http import HttpRequest


def business(request: HttpRequest) -> dict:
    """Expose the configured public contact details; empty values are hidden by templates."""
    whatsapp_digits = "".join(ch for ch in settings.BUSINESS["whatsapp"] if ch.isdigit())
    # Spaces and dashes are dropped so phones dial the number as written, for example tel:03491804120.
    phone_dial = "".join(ch for ch in settings.BUSINESS["phone"] if ch.isdigit() or ch == "+")
    return {
        "business": settings.BUSINESS,
        "business_phone_url": f"tel:{phone_dial}" if phone_dial else "",
        "business_whatsapp_url": f"https://wa.me/{whatsapp_digits}" if whatsapp_digits else "",
    }
