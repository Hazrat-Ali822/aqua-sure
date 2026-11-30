"""Small builders for master data used across Sprint 3+ tests. Synthetic data only."""

from datetime import date
from decimal import Decimal

from apps.accounts.models import User
from apps.catalog.models import ContainerType, Product, ProductPrice, ProductVariant, Unit, UnitType
from apps.customers.models import Customer
from apps.delivery.models import Vehicle, VehicleType
from apps.employees.models import Employee
from apps.inventory.models import Warehouse, WarehouseType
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


# ---- Sprint 4: sales and routes ----------------------------------------------------------------


def customer(code="CUST-1", name="Test Customer", **kwargs):
    return Customer.objects.create(customer_code=code, name=name, **kwargs)


def employee(code="EMP-1", name="Test Salesman", user=None):
    return Employee.objects.create(employee_code=code, full_name=name, user=user)


def price(variant_record, amount, *, price_type="retail", customer=None, effective_from=None):
    return ProductPrice.objects.create(
        product_variant=variant_record,
        price_type="customer" if customer is not None else price_type,
        customer=customer,
        unit_price=Decimal(amount),
        effective_from=effective_from or date(2026, 1, 1),
    )


def container_type(code="BTL-19", name="19 L bottle"):
    return ContainerType.objects.get_or_create(code=code, defaults={"name": name})[0]


def returnable_variant(sku="AS-19L", capacity=Decimal("19")):
    record = variant(sku, capacity)
    record.is_returnable = True
    record.container_type = container_type()
    record.save(update_fields=["is_returnable", "container_type"])
    return record


def vehicle_location(code="VAN-1", registration="LEB-1001"):
    van = Vehicle.objects.create(registration_number=registration, vehicle_type=VehicleType.VAN)
    return Warehouse.objects.create(
        code=code, name=f"Van {registration}", warehouse_type=WarehouseType.VEHICLE, vehicle=van
    )
