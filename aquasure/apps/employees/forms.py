from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.core.forms import MasterDataForm

from .models import Employee


class EmployeeForm(MasterDataForm):
    class Meta:
        model = Employee
        fields = [
            "employee_code",
            "full_name",
            "designation",
            "department",
            "phone",
            "email",
            "joining_date",
            "employment_status",
            "user",
        ]
        labels = {"user": "Sign-in account"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Offer active accounts that are not yet linked to another employee.
        self.fields["user"].queryset = get_user_model().objects.order_by("username")
        self.limit_choices("user", Q(is_active=True, employee__isnull=True))
