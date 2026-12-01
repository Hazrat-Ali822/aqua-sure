from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.employees.models import Employee
from apps.inventory.models import Warehouse

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def month_start():
    return timezone.localdate().replace(day=1)


class ReportForm(forms.Form):
    """Report filters. An empty filter uses the field's initial value."""

    def value(self, name):
        field = self.fields[name]
        if self.is_bound and self.is_valid():
            cleaned = self.cleaned_data.get(name)
            if cleaned not in (None, ""):
                return cleaned
        initial = field.initial
        return initial() if callable(initial) else initial


class DateRangeForm(ReportForm):
    start = forms.DateField(label="From", widget=DATE_INPUT, required=False, initial=month_start)
    end = forms.DateField(label="To", widget=DATE_INPUT, required=False, initial=timezone.localdate)

    def dates(self):
        start, end = self.value("start"), self.value("end")
        return (end, start) if start > end else (start, end)


class SalesForm(DateRangeForm):
    GROUPS = (
        ("product", "Product"),
        ("customer", "Customer"),
        ("salesman", "Salesman"),
        ("channel", "Channel"),
        ("day", "Day"),
    )
    group_by = forms.ChoiceField(label="Group by", choices=GROUPS, required=False, initial="product")


class RouteForm(DateRangeForm):
    salesman = forms.ModelChoiceField(
        queryset=Employee.objects.filter(Q(loads__isnull=False)).distinct().order_by("full_name"),
        required=False,
        empty_label="All salesmen",
    )


class StockForm(DateRangeForm):
    warehouse = forms.ModelChoiceField(
        queryset=Warehouse.objects.order_by("warehouse_type", "name"),
        required=False,
        empty_label="All locations (transfers excluded)",
    )
