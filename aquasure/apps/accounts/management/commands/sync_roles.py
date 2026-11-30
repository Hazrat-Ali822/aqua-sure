from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.roles import ROLE_PERMISSIONS
from apps.audit.models import AuditEvent
from apps.audit.services import record_event


def resolve_permissions(names: tuple[str, ...]) -> list[Permission]:
    """Look up ``app_label.codename`` strings; fail loudly if any is unknown."""
    resolved = []
    for name in names:
        app_label, _, codename = name.partition(".")
        try:
            resolved.append(Permission.objects.get(content_type__app_label=app_label, codename=codename))
        except Permission.DoesNotExist as exc:
            raise CommandError(f"Unknown permission {name!r}. Run migrations first.") from exc
    return resolved


class Command(BaseCommand):
    help = "Create the SRS roles as groups and set their permissions from apps/accounts/roles.py."

    @transaction.atomic
    def handle(self, *args, **options):
        summary = {}
        for role, permission_names in ROLE_PERMISSIONS.items():
            group, created = Group.objects.get_or_create(name=role)
            group.permissions.set(resolve_permissions(permission_names))
            summary[role] = sorted(permission_names)
            state = "created" if created else "updated"
            self.stdout.write(f"{role}: {state}, {len(permission_names)} permission(s)")
        record_event(AuditEvent.Action.ROLES_SYNCED, details={"roles": summary})
        self.stdout.write(self.style.SUCCESS(f"Synchronised {len(summary)} roles."))
