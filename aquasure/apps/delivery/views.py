from django.db.models import Q

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
)

from .forms import VehicleForm
from .models import OwnershipType, Vehicle


def capacity(vehicle: Vehicle) -> str:
    if vehicle.capacity_value is None:
        return ""
    value = format(vehicle.capacity_value, "f").rstrip("0").rstrip(".")
    return f"{value} {vehicle.capacity_unit.symbol}"


class VehicleViewMixin:
    model = Vehicle
    form_class = VehicleForm
    url_namespace = "delivery"
    url_prefix = "vehicle"
    nav_key = "vehicles"
    add_links = {"owner_employee": ("employees:employee_create", "Add a new employee")}


class VehicleListView(VehicleViewMixin, RecordListView):
    columns = (
        Column("Registration", "registration_number"),
        Column("Type", "get_vehicle_type_display"),
        Column("Ownership", "get_ownership_type_display"),
        Column("Owner", "owner_employee"),
        Column("Capacity", capacity),
        Column("Active", "active"),
    )
    search_fields = ("registration_number", "owner_employee__full_name")
    select_related = ("owner_employee", "capacity_unit")
    filters = (
        ACTIVE_FILTER,
        ListFilter(
            name="ownership",
            label="Ownership",
            options=(("", "All"), *OwnershipType.choices),
            lookups={value: Q(ownership_type=value) for value in OwnershipType.values},
        ),
    )


class VehicleCreateView(VehicleViewMixin, RecordCreateView):
    pass


class VehicleUpdateView(VehicleViewMixin, RecordUpdateView):
    pass
