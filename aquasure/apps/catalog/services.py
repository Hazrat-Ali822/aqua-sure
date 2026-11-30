"""Price lookup used by sales documents (FR-009, FR-010)."""

from datetime import date

from django.db.models import Q

from .models import PriceType, ProductPrice, ProductVariant


def get_effective_price(
    variant: ProductVariant, *, on_date: date, price_type: str, customer=None
) -> ProductPrice | None:
    """Return the price that applies on ``on_date``.

    A customer-specific price for ``customer`` wins; otherwise the general price of ``price_type``.
    Sales lines must copy the returned ``unit_price`` so later price changes never alter them (FR-010).
    """
    if price_type == PriceType.CUSTOMER:
        raise ValueError(
            "Pass the general price type; customer-specific prices are found through 'customer'."
        )
    in_effect = ProductPrice.objects.filter(product_variant=variant, effective_from__lte=on_date).filter(
        Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)
    )
    if customer is not None:
        special = in_effect.filter(price_type=PriceType.CUSTOMER, customer=customer).first()
        if special is not None:
            return special
    return in_effect.filter(price_type=price_type, customer__isnull=True).first()
