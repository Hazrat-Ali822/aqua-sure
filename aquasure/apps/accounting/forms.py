import uuid
from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core.documents import Table, table_row
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.core.periods import quick_periods

from .models import Account, PostingAccount

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
JOURNAL_ROWS = 8


class AccountForm(MasterDataForm):
    class Meta:
        model = Account
        fields = ["code", "name", "account_type", "is_cash", "description", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_postings = bool(self.instance.pk) and self.instance.lines.exists()
        self.used_by_rule = (
            bool(self.instance.pk) and PostingAccount.objects.filter(account=self.instance).exists()
        )
        if self.instance.pk and (self.has_postings or self.used_by_rule or self.instance.system_controlled):
            for name in ("account_type", "is_cash"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "Fixed: the account has postings or is used by a posting rule."
        if self.used_by_rule:
            self.fields["active"].disabled = True
            self.fields["active"].help_text = "Business documents post to this account, so it stays active."

    note = (
        "Accounts used by business documents (stock, receivables, payables, payroll) keep their type, "
        "and only their name and description can change."
    )


class ManualJournalForm(AccessibleErrorsMixin, forms.Form):
    """A balanced journal for entries no business document makes: capital, loans, bank charges,
    depreciation, opening cash and bank balances."""

    entry_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate)
    description = forms.CharField(max_length=255)
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        accounts = Account.objects.filter(active=True, system_controlled=False).order_by("code")
        for row in range(1, JOURNAL_ROWS + 1):
            self.fields[f"account_{row}"] = forms.ModelChoiceField(
                label=f"Line {row} account", queryset=accounts, required=False
            )
            for side in ("debit", "credit"):
                self.fields[f"{side}_{row}"] = forms.DecimalField(
                    label=f"Line {row} {side} (PKR)",
                    max_digits=14,
                    decimal_places=2,
                    min_value=Decimal("0"),
                    required=False,
                )
            self.fields[f"memo_{row}"] = forms.CharField(
                label=f"Line {row} memo", max_length=255, required=False
            )

    @property
    def header_fields(self):
        return [self["entry_date"], self["description"]]

    @property
    def tables(self):
        rows = [
            table_row(
                str(row),
                inputs=[
                    self[f"account_{row}"],
                    self[f"debit_{row}"],
                    self[f"credit_{row}"],
                    self[f"memo_{row}"],
                ],
            )
            for row in range(1, JOURNAL_ROWS + 1)
        ]
        return [
            Table(
                "Lines",
                ["Line", "Account", "Debit (PKR)", "Credit (PKR)", "Memo"],
                rows,
                hint="Each line is a debit or a credit. Total debits must equal total credits. "
                "Leave unused lines empty.",
            )
        ]

    def clean(self):
        cleaned = super().clean()
        self.lines = []
        for row in range(1, JOURNAL_ROWS + 1):
            account = cleaned.get(f"account_{row}")
            debit, credit = (
                cleaned.get(f"debit_{row}") or Decimal("0"),
                cleaned.get(f"credit_{row}") or Decimal("0"),
            )
            if account is None and not debit and not credit:
                continue
            if account is None:
                self.add_error(f"account_{row}", "Choose the account for this line.")
            elif bool(debit) == bool(credit):
                self.add_error(f"debit_{row}", "Enter either a debit or a credit.")
            else:
                self.lines.append((account, debit, credit, cleaned.get(f"memo_{row}", "")))
        if not self.errors and len(self.lines) < 2:
            raise forms.ValidationError("A journal needs at least two lines.")
        return cleaned


class AsOfForm(forms.Form):
    as_of = forms.DateField(label="As of", widget=DATE_INPUT, required=False, initial=timezone.localdate)

    def as_of_date(self):
        if self.is_valid() and self.cleaned_data.get("as_of"):
            return self.cleaned_data["as_of"]
        return timezone.localdate()


def month_start():
    return timezone.localdate().replace(day=1)


class DateRangeForm(forms.Form):
    start = forms.DateField(label="From", widget=DATE_INPUT, required=False, initial=month_start)
    end = forms.DateField(label="To", widget=DATE_INPUT, required=False, initial=timezone.localdate)

    def is_custom(self) -> bool:
        current = self.dates()
        return not any((start, end) == current for _label, start, end in quick_periods())

    def dates(self):
        today = timezone.localdate()
        start, end = today.replace(day=1), today
        if self.is_valid():
            start = self.cleaned_data.get("start") or start
            end = self.cleaned_data.get("end") or end
        if start > end:
            start, end = end, start
        return start, end


class LedgerForm(DateRangeForm):
    account = forms.ModelChoiceField(queryset=Account.objects.order_by("code"), required=False)

    field_order = ["account", "start", "end"]
