"""Extra access for one person: what Setup > Users adds on top of the person's roles.

The access is kept as the person's own permissions (``user.user_permissions``), which Django adds to the
permissions of their roles when it asks "may this person do this?". So the menu, the lists and the forms
need no change, and ``manage.py sync_roles`` (which only rewrites roles) leaves it alone.

Only the permissions named in ``roles.ACCESS_AREAS`` are ever added or taken away here. Anything else a
person holds (a permission given on the administration site) is kept as it is.
"""

from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Q

from . import roles

NO_EXTRA_ACCESS = "No extra access"


def field_name(area: roles.Area) -> str:
    return f"access_{area.key}"


def choices(area: roles.Area) -> list[tuple[str, str]]:
    return [("", NO_EXTRA_ACCESS), *((level, area.level_label(level)) for level in area.levels)]


def managed_names() -> frozenset[str]:
    """Every permission this screen may give, which is also every one it may take away."""
    return frozenset(name for area in roles.ACCESS_AREAS for name in area.permissions(area.levels[-1]))


def wanted_names(levels: dict[str, str]) -> set[str]:
    """The permissions that the chosen level of each area gives (area key -> level; "" gives nothing)."""
    names: set[str] = set()
    for area in roles.ACCESS_AREAS:
        if levels.get(area.key):
            names.update(area.permissions(levels[area.key]))
    return names


def permission_names(user) -> set[str]:
    """The permissions given to this person directly, as "app_label.codename"."""
    if "user_permissions" in getattr(user, "_prefetched_objects_cache", {}):
        held = user.user_permissions.all()  # the list screen loads them for everybody at once
    else:
        held = user.user_permissions.select_related("content_type")
    return {f"{permission.content_type.app_label}.{permission.codename}" for permission in held}


def levels_of(user) -> dict[str, str]:
    """For each area, the highest level the person has in full ("" for none)."""
    held = permission_names(user)
    result = {}
    for area in roles.ACCESS_AREAS:
        level = ""
        for candidate in area.levels:
            if not set(area.permissions(candidate)) <= held:
                break
            level = candidate
        result[area.key] = level
    return result


def find_permissions(names) -> list[Permission]:
    """The permission records for ``app_label.codename`` names; a name that does not exist is a bug."""
    names = set(names)
    if not names:
        return []
    query = Q()
    for name in names:
        app_label, _, codename = name.partition(".")
        query |= Q(content_type__app_label=app_label, codename=codename)
    found = list(Permission.objects.filter(query))
    if len(found) != len(names):
        raise ImproperlyConfigured("An access area names a permission that does not exist. Run migrations.")
    return found


def save_levels(user, levels: dict[str, str]) -> None:
    """Make the person's own permissions match ``levels``, leaving every permission outside the areas."""
    managed = set(find_permissions(managed_names()))
    wanted = set(find_permissions(wanted_names(levels)))
    kept = set(user.user_permissions.all()) - managed
    user.user_permissions.set(kept | wanted)


def access_text(user) -> str:
    """ "Customers: View only; Suppliers: View and add new", for the Users list and the activity log."""
    levels = levels_of(user)
    parts = [
        f"{area.label}: {area.level_label(levels[area.key])}"
        for area in roles.ACCESS_AREAS
        if levels[area.key]
    ]
    return "; ".join(parts)
