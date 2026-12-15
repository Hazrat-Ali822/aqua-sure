"""Template helpers for the page layouts: the ERP menu, and links to stylesheets and scripts."""

import os

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

from apps.core.menu import build_menu

register = template.Library()


@register.simple_tag(takes_context=True)
def app_menu(context):
    """The sidebar sections, the open section's tabs and the pages to save offline, for this user and page.

    The page's view says where it belongs with ``nav_key`` (or, without one, by its URL namespace).
    """
    request = context["request"]
    namespace = request.resolver_match.namespace if request.resolver_match else ""
    return build_menu(request.user, context.get("nav_key", ""), namespace)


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
