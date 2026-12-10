from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.formats import show_datetime


class ImmutableRecordError(Exception):
    """Raised when code tries to change or remove an append-only record."""


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError("Audit events are append-only and cannot be updated.")

    def delete(self):
        raise ImmutableRecordError("Audit events are append-only and cannot be deleted.")


class AuditEvent(models.Model):
    """An append-only record of a security-relevant or business-relevant action (SRS FR-004, FR-005).

    The model and queryset reject updates and deletes; on PostgreSQL a database trigger
    enforces the same rule for any other code path.
    """

    class Action(models.TextChoices):
        LOGIN = "auth.login", "Signed in"
        LOGIN_FAILED = "auth.login_failed", "Sign-in failed"
        LOGOUT = "auth.logout", "Signed out"
        PASSWORD_CHANGED = "auth.password_changed", "Password changed"
        ROLES_SYNCED = "rbac.roles_synced", "Roles synchronised"
        RECORD_CREATED = "record.created", "Record created"
        RECORD_UPDATED = "record.updated", "Record updated"
        RECORD_APPROVED = "record.approved", "Record approved"
        RECORD_CANCELLED = "record.cancelled", "Record cancelled"
        RECORD_POSTED = "record.posted", "Document posted"
        RECORD_REVERSED = "record.reversed", "Document reversed"

    occurred_at = models.DateTimeField(default=timezone.now, db_index=True, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    # Snapshot of the username: kept for failed sign-ins (no user) and for readable history.
    actor_username = models.CharField(max_length=150, blank=True, editable=False)
    action = models.CharField(max_length=64, choices=Action.choices, editable=False)
    object_type = models.CharField(max_length=100, blank=True, editable=False)
    object_id = models.CharField(max_length=64, blank=True, editable=False)
    object_repr = models.CharField(max_length=200, blank=True, editable=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True, editable=False)
    details = models.JSONField(default=dict, blank=True, editable=False)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at", "-id"]
        default_permissions = ("view",)
        indexes = [models.Index(fields=["object_type", "object_id"], name="audit_event_object_idx")]

    def __str__(self) -> str:
        who = self.actor_username or "system"
        return f"{self.get_action_display()} by {who} at {show_datetime(self.occurred_at)}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Audit events are append-only and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Audit events are append-only and cannot be deleted.")
