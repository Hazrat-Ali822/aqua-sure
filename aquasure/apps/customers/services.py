"""Customers made on the spot, while a sale or a delivery is being saved."""

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.models import next_document_number

from .models import WALK_IN, Customer


def named_buyer(*, name: str, phone: str, user, request=None) -> Customer:
    """The customer with this phone number, or a new cash-only one.

    Used when a walk-in takes a bottle away: the bottle needs somebody to be asked for it. Call inside
    the transaction that saves the sale, so nobody is left behind by a sale that is refused.
    """
    existing = Customer.objects.filter(phone=phone, active=True).exclude(customer_type=WALK_IN).first()
    if existing is not None:
        return existing
    code = next_document_number("CUST")
    while Customer.objects.filter(customer_code=code).exists():
        code = next_document_number("CUST")
    customer = Customer.objects.create(customer_code=code, name=name, phone=phone)
    record_event(
        AuditEvent.Action.RECORD_CREATED,
        actor=user,
        request=request,
        obj=customer,
        details={"added_from": "a sale with a bottle taken away"},
    )
    return customer


def walk_in() -> Customer | None:
    return Customer.objects.filter(active=True, customer_type=WALK_IN).order_by("pk").first()
