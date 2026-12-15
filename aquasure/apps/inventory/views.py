from django.db.models import Q

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
)
from apps.core.suggestions import most_used

from .forms import WarehouseForm
from .models import Warehouse, WarehouseType


class WarehouseViewMixin:
    model = Warehouse
    form_class = WarehouseForm
    url_namespace = "inventory"
    url_prefix = "warehouse"
    nav_key = "warehouses"
    record_name = "godown"

    def suggestions(self):
        return {**super().suggestions(), "godown-addresses": most_used(Warehouse.objects.all(), "address")}


class WarehouseListView(WarehouseViewMixin, RecordListView):
    title = "Godowns"
    add_label = "New godown"
    description = "The main godown, the damaged-stock godown, and one stock place for each delivery vehicle."
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Type", "get_warehouse_type_display"),
        Column("Vehicle", "vehicle"),
        Column("Custodian", "custodian_employee"),
        Column("Default", "is_default"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name", "vehicle__registration_number", "custodian_employee__full_name")
    select_related = ("vehicle", "custodian_employee")
    filters = (
        ACTIVE_FILTER,
        ListFilter(
            name="type",
            label="Type",
            options=(("", "All types"), *WarehouseType.choices),
            lookups={value: Q(warehouse_type=value) for value in WarehouseType.values},
        ),
    )


class WarehouseCreateView(WarehouseViewMixin, RecordCreateView):
    pass


class WarehouseUpdateView(WarehouseViewMixin, RecordUpdateView):
    pass
