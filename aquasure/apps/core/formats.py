"""How dates and times are shown on screen: one format everywhere, for example 8 Dec 2026."""

from datetime import date, datetime

from django.utils import timezone


def show_date(value) -> str:
    """8 Dec 2026. A date-time is first moved to local time."""
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        value = value.date()
    return f"{value.day} {value:%b %Y}"


def show_datetime(value) -> str:
    """8 Dec 2026, 14:14, in local time."""
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        return f"{show_date(value)}, {value:%H:%M}"
    if isinstance(value, date):
        return show_date(value)
    return str(value)
