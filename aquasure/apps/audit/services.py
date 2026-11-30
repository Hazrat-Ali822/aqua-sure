"""The single entry point for writing audit events."""

import ipaddress

from django.db import models
from django.http import HttpRequest

from apps.core.http import client_ip

from .models import AuditEvent

USERNAME_MAX_LENGTH = 150
REPR_MAX_LENGTH = 200


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def record_event(
    action: str,
    *,
    actor=None,
    request: HttpRequest | None = None,
    obj: models.Model | None = None,
    username: str = "",
    details: dict | None = None,
) -> AuditEvent:
    """Append one audit event. Never pass secrets (passwords, tokens) in ``details``."""
    if actor is not None and not actor.is_authenticated:
        actor = None
    actor_username = actor.get_username() if actor is not None else username
    event = AuditEvent(
        action=action,
        actor=actor,
        actor_username=(actor_username or "")[:USERNAME_MAX_LENGTH],
        ip_address=_valid_ip(client_ip(request)) if request is not None else None,
        details=details or {},
    )
    if obj is not None:
        event.object_type = obj._meta.label_lower
        event.object_id = str(obj.pk)
        event.object_repr = str(obj)[:REPR_MAX_LENGTH]
    event.save()
    return event
