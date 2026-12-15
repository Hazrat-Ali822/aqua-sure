from django.db.models import Q

from apps.core.forms import MasterDataForm, OpenListMixin
from apps.employees.models import WORKING_STATUSES

from .models import VEHICLE_TYPES, Vehicle


class VehicleForm(OpenListMixin, MasterDataForm):
    open_lists = {"vehicle_type": ("vehicle-types", VEHICLE_TYPES)}

    class Meta:
        model = Vehicle
        fields = [
            "registration_number",
            "vehicle_type",
            "ownership_type",
            "owner_employee",
            "capacity_value",
            "capacity_unit",
            "active",
        ]
        labels = {"capacity_value": "Load capacity"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_choices("owner_employee", Q(employment_status__in=WORKING_STATUSES))
        self.limit_to_active("capacity_unit")
