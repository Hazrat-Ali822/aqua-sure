"""Template helpers for the ERP sidebar."""

from django import template

register = template.Library()


@register.filter
def one_of(value, choices: str) -> bool:
    """True when value exactly matches one of the space-separated choices.

    The sidebar uses it to open the group holding the current page:
    ``nav_key|one_of:"loads drops shortages"``. An empty value never matches.
    """
    return bool(value) and str(value) in choices.split()
