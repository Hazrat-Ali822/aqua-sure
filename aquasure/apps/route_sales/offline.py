"""The pages a salesman needs while on the road, so that the phone can save them ahead of time.

A delivery is recorded on the load's own pages (the spot-delivery form, and one form for each
pre-booked order). None of them is a menu link, so a phone would not have them saved unless the
salesman had opened each one while online (docs/offline-design.md, phase 3).
"""

from django.db.models import Q
from django.urls import reverse

from .models import Delivery, DropStatus, LoadStatus, SalesmanLoad

# A salesman has one or two loads open at a time; the limit only stops a bad data entry from making a
# phone fetch hundreds of pages.
MOST_LOADS = 5


def field_pages(user) -> list[str]:
    """Addresses to save on the phone of ``user`` for the loads they are on the road with."""
    if not user.has_perm("route_sales.add_delivery"):
        return []
    loads = list(
        SalesmanLoad.objects.filter(
            Q(salesman__user=user, status=LoadStatus.ISSUED)
            | Q(salesman__user=user, status=LoadStatus.ON_ROUTE)
            | Q(driver__user=user, status=LoadStatus.ON_ROUTE)
        ).order_by("-load_date", "-pk")[:MOST_LOADS]
    )
    pages = []
    for load in loads:
        pages.append(reverse("route_sales:load_detail", args=[load.pk]))
        pages.append(reverse("route_sales:drop_create", args=[load.pk]))
        planned = Delivery.objects.filter(load=load, status=DropStatus.PLANNED, order__isnull=False)
        for drop in planned.order_by("pk"):
            pages.append(reverse("route_sales:drop_post", args=[drop.pk]))
    return pages
