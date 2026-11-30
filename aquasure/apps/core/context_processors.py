"""Template context shared by every page."""

from django.conf import settings
from django.http import HttpRequest


def business(request: HttpRequest) -> dict:
    """Expose the configured public contact details; empty values are hidden by templates."""
    whatsapp_digits = "".join(ch for ch in settings.BUSINESS["whatsapp"] if ch.isdigit())
    return {
        "business": settings.BUSINESS,
        "business_whatsapp_url": f"https://wa.me/{whatsapp_digits}" if whatsapp_digits else "",
    }
