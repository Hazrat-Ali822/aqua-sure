from django import template
from django.conf import settings

from apps.offline.rules import entry_mode

register = template.Library()


@register.simple_tag
def offline_mode(path: str) -> str:
    """The value for a form's data-offline attribute: "queue" or "online-only"."""
    return entry_mode(path)


@register.simple_tag
def device_lock_settings() -> dict:
    """What the device lock (static/js/lock.js) is told: minutes idle, and whether a PIN is a must."""
    return {
        "idle_minutes": settings.OFFLINE_IDLE_LOCK_MINUTES,
        "pin_required": "1" if settings.OFFLINE_PIN_REQUIRED else "",
    }
