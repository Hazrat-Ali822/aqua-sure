"""Request helpers shared by security features."""

from django.conf import settings
from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    """Return the client IP address, trusting only the configured number of reverse proxies.

    Each trusted proxy appends the address it received the request from to X-Forwarded-For,
    so the real client is the entry NUM_PROXIES positions from the right. Entries further left
    are client-controlled and are never trusted.
    """
    num_proxies = settings.NUM_PROXIES
    if num_proxies > 0:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        addresses = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(addresses) >= num_proxies:
            return addresses[-num_proxies]
    return request.META.get("REMOTE_ADDR", "")
