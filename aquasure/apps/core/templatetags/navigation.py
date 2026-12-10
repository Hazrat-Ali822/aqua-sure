"""Template helpers for the page layouts: the ERP sidebar, and links to stylesheets and scripts."""

import os

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.filter
def one_of(value, choices: str) -> bool:
    """True when value exactly matches one of the space-separated choices.

    The sidebar uses it to open the group holding the current page:
    ``nav_key|one_of:"loads drops shortages"``. An empty value never matches.
    """
    return bool(value) and str(value) in choices.split()


@register.simple_tag
def asset(path: str) -> str:
    """The static URL of ``path``; in local development with "?v=<time the file last changed>".

    On the servers the file names already carry a fingerprint (CompressedManifestStaticFilesStorage),
    so a changed file gets a new name. Local runserver has no fingerprint, so without this a browser
    could keep showing yesterday's styles until Ctrl+F5.
    """
    url = static(path)
    if settings.DEBUG:
        found = finders.find(path)
        if found:
            url = f"{url}?v={int(os.path.getmtime(found))}"
    return url
