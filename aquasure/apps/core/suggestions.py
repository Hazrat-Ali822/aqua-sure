"""Suggestions for a text box: the values already saved in a field, most used first.

The browser shows them as the person types and still takes anything typed, so an address can be
searched for among the saved ones or simply typed new. Nothing here limits what may be saved.
"""

from django.db.models import Count

LIMIT = 200


def most_used(queryset, field: str, limit: int = LIMIT) -> list[str]:
    """The values saved in ``field``, the most used first and then by name. Blank values are left out."""
    rows = (
        queryset.exclude(**{field: ""})
        .values(field)
        .annotate(uses=Count("pk"))
        .order_by("-uses", field)[:limit]
    )
    return [row[field] for row in rows]


def suggest_from(field, list_id: str) -> None:
    """Tie a form field's text box to the suggestion list with this id (the form page prints the list)."""
    field.widget.attrs.update({"list": list_id, "autocomplete": "off"})


def standard_and_used(standard, queryset, field: str) -> list[str]:
    """The names already used in ``field`` (the most used first), then the standard names not used yet."""
    used = most_used(queryset, field)
    seen = {name.casefold() for name in used}
    return used + [name for name in standard if name.casefold() not in seen]
