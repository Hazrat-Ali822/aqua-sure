"""Small builders for master data used across Sprint 3+ tests. Synthetic data only."""

from decimal import Decimal

from apps.accounts.models import User
from apps.catalog.models import Product, ProductVariant, Unit, UnitType
from apps.inventory.models import Warehouse
from apps.materials.models import RawMaterial
from apps.suppliers.models import Supplier


def unit(symbol="pc", name="Piece", unit_type=UnitType.COUNT, decimal_places=0) -> Unit:
    return Unit.objects.get_or_create(
        symbol=symbol, defaults={"name": name, "unit_type": unit_type, "decimal_places": decimal_places}
    )[0]


def material(code="CAP", name="Cap 55 mm", minimum=Decimal("0")) -> RawMaterial:
    return RawMaterial.objects.create(material_code=code, name=name, unit=unit(), minimum_stock=minimum)


def variant(sku="AS-19L", capacity=Decimal("19")) -> ProductVariant:
    litre = unit("L", "Litre", UnitType.VOLUME, 3)
    product, _ = Product.objects.get_or_create(product_code="WATER", defaults={"name": "AQUA SURE Water"})
    return ProductVariant.objects.create(
        product=product, sku=sku, capacity_value=capacity, capacity_unit=litre
    )


def warehouse(code="MAIN", name="Main warehouse", **kwargs) -> Warehouse:
    return Warehouse.objects.create(code=code, name=name, **kwargs)


def supplier(code="SUP-1", name="Test Supplier") -> Supplier:
    return Supplier.objects.create(supplier_code=code, name=name)


def user(username="poster") -> User:
    return User.objects.create_user(username, password="a-long-test-password-1")
