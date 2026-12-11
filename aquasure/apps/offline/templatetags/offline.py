from django import template

from apps.offline.rules import entry_mode

register = template.Library()


@register.simple_tag
def offline_mode(path: str) -> str:
    """The value for a form's data-offline attribute: "queue" or "online-only"."""
    return entry_mode(path)
