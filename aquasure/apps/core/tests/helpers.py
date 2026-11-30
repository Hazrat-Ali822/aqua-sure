"""Shared helpers for view tests."""

from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command

from apps.accounts.models import User

PASSWORD = "a-long-test-password-1"


def sync_roles() -> None:
    call_command("sync_roles", stdout=StringIO())


def make_user(username: str, *roles: str) -> User:
    user = User.objects.create_user(username, password=PASSWORD)
    for role in roles:
        user.groups.add(Group.objects.get(name=role))
    return user


def formset_data(rows: list[dict], *, initial: int = 0, prefix: str = "items") -> dict:
    """Management form plus row fields for an inline formset POST."""
    data = {
        f"{prefix}-TOTAL_FORMS": str(len(rows)),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }
    for index, row in enumerate(rows):
        for key, value in row.items():
            data[f"{prefix}-{index}-{key}"] = value
    return data
