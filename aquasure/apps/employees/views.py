from django.db.models import Q

from apps.core.crud import Column, ListFilter, RecordCreateView, RecordListView, RecordUpdateView

from .forms import EmployeeForm
from .models import WORKING_STATUSES, Employee, EmploymentStatus


class EmployeeViewMixin:
    model = Employee
    form_class = EmployeeForm
    url_namespace = "employees"
    url_prefix = "employee"
    nav_key = "employees"


class EmployeeListView(EmployeeViewMixin, RecordListView):
    columns = (
        Column("Code", "employee_code"),
        Column("Name", "full_name"),
        Column("Designation", "designation"),
        Column("Department", "department"),
        Column("Phone", "phone"),
        Column("Status", "get_employment_status_display"),
        Column("Sign-in account", "user"),
    )
    search_fields = ("employee_code", "full_name", "designation", "department", "phone")
    select_related = ("user",)
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("working", "Active or on leave"), *EmploymentStatus.choices, ("all", "All")),
            lookups={
                "working": Q(employment_status__in=WORKING_STATUSES),
                **{value: Q(employment_status=value) for value in EmploymentStatus.values},
            },
            default="working",
        ),
    )


class EmployeeCreateView(EmployeeViewMixin, RecordCreateView):
    pass


class EmployeeUpdateView(EmployeeViewMixin, RecordUpdateView):
    pass
