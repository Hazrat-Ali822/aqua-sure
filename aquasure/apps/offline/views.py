"""The pieces a browser needs to install the ERP as an app and keep working without internet.

See docs/offline-design.md. The service worker lives at /app/sw.js, so its scope is /app/ and
the public website is never touched by it.
"""

from pathlib import Path

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET
from django.views.generic import TemplateView

SERVICE_WORKER_FILE = Path(__file__).resolve().parent / "serviceworker.js"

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


@require_GET
def service_worker(request: HttpRequest) -> HttpResponse:
    """The service worker script. It must not be cached for long, so a fix reaches every device."""
    response = HttpResponse(SERVICE_WORKER_FILE.read_text(encoding="utf-8"), content_type="text/javascript")
    response.headers["Cache-Control"] = "no-cache"
    return response


class OfflinePageView(TemplateView):
    """Shown when a page was never saved on this device and the server cannot be reached."""

    template_name = "app/offline.html"
