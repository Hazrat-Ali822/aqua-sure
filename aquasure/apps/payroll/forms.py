import uuid
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.accounting.models import Account
from apps.core.crud import money
from apps.core.documents import Table, table_row
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.employees.models import WORKING_STATUSES, Employee

from .models import MANUAL_CATEGORIES, ItemCategory, SalaryComponent, SalaryStructureLine
from .services import ManualLine

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
NEW_LINE_ROWS = 3
RECOVERY_CATEGORIES = [ItemCategory.SHORTAGE_RECOVERY, ItemCategory.ADVANCE_RECOVERY]


def amount_field(label: str, *, required=False) -> forms.DecimalField:
    return forms.DecimalField(
        label=label, max_digits=14, decimal_places=2, min_value=Decimal("0"), required=required
    )


def cash_accounts():
    return Account.objects.filter(is_cash=True, active=True).order_by("code")


class SalaryComponentForm(MasterDataForm):
    class Meta:
        model = SalaryComponent
        fields = ["code", "name", "component_type", "description", "active"]


class SalaryStructureLineForm(MasterDataForm):
    class Meta:
        model = SalaryStructureLine
        fields = ["employee", "component", "amount", "effective_from", "effective_to"]

    note = (
        "Pay is monthly and not pro-rated. To change a salary, end the current line and add a new one "
        "from the date the change applies. A line that has started can only be given an end date."
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_choices("employee", Q(employment_status__in=WORKING_STATUSES))
        self.limit_to_active("component")
        if self.instance.pk and self.instance.effective_from <= timezone.localdate():
            for name in ("employee", "component", "amount", "effective_from"):
                self.fields[name].disabled = True


class AdvanceForm(AccessibleErrorsMixin, forms.Form):
    employee = forms.ModelChoiceField(
        queryset=Employee.objects.filter(employment_status__in=WORKING_STATUSES)
    )
    advance_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate)
    amount = amount_field("Amount (PKR)", required=True)
    paid_from = forms.ModelChoiceField(label="Paid from", queryset=cash_accounts())
    reason = forms.CharField(max_length=255)
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def header_fields(self):
        return [self["employee"], self["advance_date"], self["amount"], self["paid_from"], self["reason"]]

    def tables(self):
        return []


class PeriodForm(AccessibleErrorsMixin, forms.Form):
    month = forms.DateField(
        label="Month",
        widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"),
        input_formats=["%Y-%m", "%Y-%m-%d"],
        help_text="Payroll periods are calendar months.",
    )

    def header_fields(self):
        return [self["month"]]

    def tables(self):
        return []


class PayrollEditForm(AccessibleErrorsMixin, forms.Form):
    """All changes to a draft in one form: line amounts, new lines and recoveries."""

    def __init__(self, *args, payroll, shortages, advances, **kwargs):
        super().__init__(*args, **kwargs)
        self.payroll = payroll
        self.lines = list(payroll.items.exclude(category__in=RECOVERY_CATEGORIES))
        recovering = {}
        for item in payroll.items.filter(category__in=RECOVERY_CATEGORIES):
            key = ("shortage", item.shortage_id) if item.shortage_id else ("advance", item.advance_id)
            recovering[key] = item.amount
        self.shortages, self.advances = shortages, advances
        for item in self.lines:
            self.fields[f"line_{item.pk}"] = amount_field(f"{item.description} amount", required=True)
            self.initial.setdefault(f"line_{item.pk}", item.amount)
        for row in range(1, NEW_LINE_ROWS + 1):
            self.fields[f"new_category_{row}"] = forms.ChoiceField(
                label=f"New line {row} kind",
                choices=[("", "Choose"), *((c.value, c.label) for c in MANUAL_CATEGORIES)],
                required=False,
            )
            self.fields[f"new_description_{row}"] = forms.CharField(
                label=f"New line {row} description", max_length=255, required=False
            )
            self.fields[f"new_amount_{row}"] = amount_field(f"New line {row} amount")
        for kind, records in (("shortage", shortages), ("advance", advances)):
            for record in records:
                name = f"recover_{kind}_{record.pk}"
                self.fields[name] = amount_field(f"Recover from {record}")
                self.initial.setdefault(name, recovering.get((kind, record.pk), ""))

    def header_fields(self):
        return []

    def tables(self):
        lines = [
            table_row(item.description, [item.get_category_display()], [self[f"line_{item.pk}"]])
            for item in self.lines
        ]
        new = [
            table_row(
                f"New {row}",
                inputs=[
                    self[f"new_category_{row}"],
                    self[f"new_description_{row}"],
                    self[f"new_amount_{row}"],
                ],
            )
            for row in range(1, NEW_LINE_ROWS + 1)
        ]
        recoveries = [
            table_row(
                str(record),
                [record.get_shortage_type_display(), money(record.outstanding)],
                [self[f"recover_shortage_{record.pk}"]],
            )
            for record in self.shortages
        ] + [
            table_row(
                str(record),
                ["Salary advance", money(record.outstanding)],
                [self[f"recover_advance_{record.pk}"]],
            )
            for record in self.advances
        ]
        return [
            Table("Lines", ["Line", "Kind", "Amount (PKR)"], lines, hint="Enter 0 to remove a line."),
            Table(
                "Add lines",
                ["Row", "Kind", "Description", "Amount (PKR)"],
                new,
                hint="Bonus, overtime, and corrections to an earlier payroll go here.",
            ),
            Table(
                "Recoveries",
                ["Owed", "Kind", "Outstanding", "Recover now (PKR)"],
                recoveries,
                empty="Nothing is owed by this employee.",
                hint="Shortages and advances are recovered when the payroll is approved.",
            ),
        ]

    def clean(self):
        cleaned = super().clean()
        self.new_lines = []
        for row in range(1, NEW_LINE_ROWS + 1):
            category = cleaned.get(f"new_category_{row}")
            description = cleaned.get(f"new_description_{row}", "").strip()
            value = cleaned.get(f"new_amount_{row}")
            if not (category or description or value):
                continue
            if not (category and description and value):
                self.add_error(f"new_amount_{row}", "A new line needs a kind, a description and an amount.")
                continue
            self.new_lines.append(ManualLine(category, description, value))
        for kind, records in (("shortage", self.shortages), ("advance", self.advances)):
            for record in records:
                value = cleaned.get(f"recover_{kind}_{record.pk}")
                if value and value > record.outstanding:
                    self.add_error(
                        f"recover_{kind}_{record.pk}", f"Only {money(record.outstanding)} is owed."
                    )
        return cleaned

    def amounts(self) -> dict:
        return {item.pk: self.cleaned_data[f"line_{item.pk}"] for item in self.lines}

    def recoveries(self, kind: str) -> dict:
        records = self.shortages if kind == "shortage" else self.advances
        return {
            record.pk: self.cleaned_data.get(f"recover_{kind}_{record.pk}") or Decimal("0")
            for record in records
        }


class PayPayrollForm(AccessibleErrorsMixin, forms.Form):
    paid_from = forms.ModelChoiceField(label="Paid from", queryset=cash_accounts())
    payment_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate)

    def header_fields(self):
        return [self["paid_from"], self["payment_date"]]

    def tables(self):
        return []
