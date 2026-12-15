from django.db.models import Q

from apps.core.forms import MasterDataForm
from apps.core.suggestions import suggest_from
from apps.employees.models import WORKING_STATUSES

from .models import Warehouse


class WarehouseForm(MasterDataForm):
    class Meta:
        model = Warehouse
        fields = [
            "code",
            "name",
            "warehouse_type",
            "vehicle",
            "custodian_employee",
            "address",
            "is_default",
            "active",
        ]
        labels = {"warehouse_type": "Godown type", "is_default": "Default godown"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        suggest_from(self.fields["address"], "godown-addresses")
        self.fields["address"].help_text = "Type it, or start typing to pick one already saved."
        # Active vehicles that do not already have a stock location.
        self.limit_choices("vehicle", Q(active=True, stock_location__isnull=True))
        self.limit_choices("custodian_employee", Q(employment_status__in=WORKING_STATUSES))
