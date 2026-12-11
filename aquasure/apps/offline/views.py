"""The pieces a browser needs to install the ERP as an app and keep working without internet.

See docs/offline-design.md. The service worker lives at /app/sw.js, so its scope is /app/ and
the public website is never touched by it.
"""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET
from django.views.generic import TemplateView

from apps.route_sales.offline import field_pages

from .rules import form_pages

SERVICE_WORKER_FILE = Path(__file__).resolve().parent / "serviceworker.js"
# The queue of entries kept on the device. The service worker and the pages share this one file.
OUTBOX_SCRIPT_FILE = Path(__file__).resolve().parent / "outbox.js"

# Written in the worker file where the number of days goes; see service_worker().
WIPE_DAYS_PLACEHOLDER = "__WIPE_AFTER_DAYS__"

# Deep Ocean (the sidebar and the logo tile) and Ice White (the page background).
THEME_COLOUR = "#063B5C"
BACKGROUND_COLOUR = "#EAF8FC"


@require_GET
def manifest(request: HttpRequest) -> JsonResponse:
    """What the browser reads to offer "Install": name, colours, icons and where the app starts."""
    home = reverse("dashboard:home")
    data = {
        "id": home,
        "name": "AQUA SURE",
        "short_name": "AQUA SURE",
        "description": "AQUA SURE business management: production, stock, routes, sales and accounts.",
        "lang": "en",
        "start_url": home,
        "scope": home,
        "display": "standalone",
        "orientation": "any",
        "theme_color": THEME_COLOUR,
        "background_color": BACKGROUND_COLOUR,
        "categories": ["business"],
        "icons": [
            {"src": static("img/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("img/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {
                "src": static("img/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


def script_response(file: Path) -> HttpResponse:
    """A script that must not be cached for long, so a fix reaches every device."""
    response = HttpResponse(file.read_text(encoding="utf-8"), content_type="text/javascript")
    response.headers["Cache-Control"] = "no-cache"
    return response


@require_GET
def service_worker(request: HttpRequest) -> HttpResponse:
    """The worker, with the number of days after which saved pages are deleted put in (0 means never)."""
    response = script_response(SERVICE_WORKER_FILE)
    response.content = response.content.replace(
        WIPE_DAYS_PLACEHOLDER.encode(), str(settings.OFFLINE_WIPE_AFTER_DAYS).encode()
    )
    return response


@require_GET
def outbox_script(request: HttpRequest) -> HttpResponse:
    return script_response(OUTBOX_SCRIPT_FILE)


@require_GET
def session_info(request: HttpRequest) -> JsonResponse:
    """Who is signed in on this device, and a fresh form token for sending kept entries.

    A device calls this before it sends entries it kept: the saved form carries a token from when
    it was saved, and signing in again changes the token. Entries are sent only when the person
    signed in now is the person who made them. Nothing here is shown to anyone else.
    """
    user = request.user
    signed_in = user.is_authenticated
    answer = {
        "user_id": user.pk if signed_in else None,
        "username": user.get_username() if signed_in else "",
        "csrf_token": get_token(request) if signed_in else "",
    }
    if signed_in and request.GET.get("forms"):
        answer["form_pages"] = list(form_pages())  # for saving the entry forms on the device
    if signed_in and request.GET.get("field"):
        answer["field_pages"] = field_pages(user)  # the pages of the loads this person is out with
    response = JsonResponse(answer)
    response.headers["Cache-Control"] = "no-store"
    return response


class OfflinePageView(TemplateView):
    """Shown when a page was never saved on this device and the server cannot be reached."""

    template_name = "app/offline.html"


class WaitingView(LoginRequiredMixin, TemplateView):
    """Entries kept on this device: waiting to be sent, sent, or refused with the reason.

    The list is built in the browser from the device's own storage (static/js/waiting.js); this
    page only supplies the frame. Any signed-in person may open it: it shows their own entries.
    """

    template_name = "app/waiting.html"
    extra_context = {"nav_key": "waiting"}
