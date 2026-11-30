"""Record authentication events in the audit log."""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditEvent
from .services import record_event


@receiver(user_logged_in, dispatch_uid="audit_user_logged_in")
def on_user_logged_in(sender, request, user, **kwargs):
    record_event(AuditEvent.Action.LOGIN, actor=user, request=request)


@receiver(user_logged_out, dispatch_uid="audit_user_logged_out")
def on_user_logged_out(sender, request, user, **kwargs):
    if user is not None:
        record_event(AuditEvent.Action.LOGOUT, actor=user, request=request)


@receiver(user_login_failed, dispatch_uid="audit_user_login_failed")
def on_user_login_failed(sender, credentials, request=None, **kwargs):
    # Django has already replaced sensitive credential values; only the username is kept.
    username = str(credentials.get("username", ""))
    record_event(AuditEvent.Action.LOGIN_FAILED, request=request, username=username)
