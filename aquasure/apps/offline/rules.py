"""Which pages an entry may be made on without a connection (docs/offline-design.md, phase 2)."""

from functools import lru_cache

from django.urls import Resolver404, URLPattern, URLResolver, get_resolver, resolve

# Never queued, even where the address has no record id: closing a month while other devices hold
# unsent entries dated in it would refuse those entries, and payroll moves money. The next five are
# edits that would otherwise be queued: the chart of accounts and how people are paid (salary and
# commission setup) are set with the accountant in front of the page (proposed; the owner and accountant
# have not confirmed it). The last three are the Users screen: a password must never wait in the
# device's queue, and who may sign in is decided with the page in front of the owner.
ONLINE_ONLY_URL_NAMES = frozenset(
    {
        "accounting:period_close",
        "accounting:period_reopen",
        "payroll:period_prepare",
        "payroll:payroll_rebuild",
        "payroll:payroll_approve",
        "payroll:payroll_pay",
        "payroll:payroll_edit",
        "accounting:account_update",
        "payroll:component_update",
        "payroll:structure_update",
        "commission:plan_update",
        "commission:assignment_update",
        "accounts:user_create",
        "accounts:user_update",
        "accounts:user_password",
    }
)

# Actions on one record that are still queued, because the field work cannot wait for a connection and
# the server re-checks everything when the entry arrives (docs/offline-design.md, phase 3):
#   a drop is posted under a lock, only while its load is on route and the drop is still planned,
#   only for goods still on the vehicle, and only for an open month.
# Everything else that carries a record id (edits, approvals, accepting or checking in a load, settling
# cash) needs the page to be current, so it stays online-only.
FIELD_ACTION_URL_NAMES = frozenset(
    {
        "route_sales:drop_create",
        "route_sales:drop_post",
    }
)

QUEUE = "queue"
ONLINE_ONLY = "online-only"


@lru_cache(maxsize=1)
def form_pages() -> tuple[str, ...]:
    """The pages where something new is entered: the ones worth saving on a device ahead of time.

    The sidebar links lead to lists; the forms are one click further, so the device would not have
    them unless it opened each one while online. By the project's naming, every page that adds a
    record is a URL named "..._create".
    """
    found = []

    def walk(patterns, prefix=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            elif isinstance(pattern, URLPattern) and (pattern.name or "").endswith("_create"):
                found.append("/" + prefix + str(pattern.pattern))

    walk(get_resolver().url_patterns)
    return tuple(sorted(path for path in found if path.startswith("/app/") and entry_mode(path) == QUEUE))


def entry_mode(path: str) -> str:
    """ "queue" when a form posting to ``path`` may be kept on the device until it can be sent.

    Forms that add something new qualify. An address with a record id in it is a change to, or an
    action on, a record that may have changed since the page was saved. It qualifies when it is one of
    the field actions above, or when its view refuses a page saved before the record changed
    (``offline_basis_check``: the record edit views). Actions such as approve, cancel and pay do not
    have that check yet and wait for the owner's decision.
    """
    try:
        match = resolve(path)
    except Resolver404:
        return ONLINE_ONLY
    if match.view_name in ONLINE_ONLY_URL_NAMES:
        return ONLINE_ONLY
    if match.kwargs or match.args:
        view_class = getattr(match.func, "view_class", None)
        checked = bool(getattr(view_class, "offline_basis_check", False))
        if not checked and match.view_name not in FIELD_ACTION_URL_NAMES:
            return ONLINE_ONLY
    return QUEUE
