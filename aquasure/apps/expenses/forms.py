from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.accounting.models import Account, AccountType
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm

from .models import Expense, ExpenseCategory, PaymentMode
from .services import ROUTE_EXPENSE_LOAD_STATUSES

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ExpenseCategoryForm(MasterDataForm):
    class Meta:
        model = ExpenseCategory
        fields = ["code", "name", "expense_account", "allowed_on_route", "description", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_choices(
            "expense_account",
            Q(
                active=True,
                system_controlled=False,
                account_type__in=[AccountType.EXPENSE, AccountType.COST_OF_SALES],
            ),
        )


class ExpenseForm(MasterDataForm):
    class Meta:
        model = Expense
        fields = [
            "category",
            "expense_date",
            "description",
            "payee",
            "amount",
            "payment_mode",
            "paid_from",
            "load",
            "receipt_reference",
        ]
        labels = {
            "category": "Type of expense",
            "expense_date": "Date",
            "description": "What it was for",
            "payee": "Paid to",
            "amount": "Amount (PKR)",
            "payment_mode": "How it was paid",
            "paid_from": "Paid from (cash or bank)",
            "load": "Salesman load",
            "receipt_reference": "Bill or receipt number",
        }

    note = "The expense posts nothing until it is approved. Approved expenses cannot be edited."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("category")
        self.limit_choices("paid_from", Q(is_cash=True, active=True))
        self.limit_choices("load", Q(status__in=ROUTE_EXPENSE_LOAD_STATUSES))
        self.fields["load"].queryset = self.fields["load"].queryset.select_related("salesman")
        self.fields["load"].label_from_instance = lambda load: (
            f"{load.load_number} ({load.salesman.full_name})"
        )
        self.fields["paid_from"].help_text = "Only for expenses paid now."
        self.fields["load"].help_text = "Only for expenses paid from a salesman's route cash."
        self.initial.setdefault("expense_date", timezone.localdate())

    def clean(self):
        cleaned = super().clean()
        mode, category = cleaned.get("payment_mode"), cleaned.get("category")
        if cleaned.get("expense_date") and cleaned["expense_date"] > timezone.localdate():
            self.add_error("expense_date", "The expense date cannot be in the future.")
        if mode == PaymentMode.PAID and not cleaned.get("paid_from"):
            self.add_error("paid_from", "Choose the cash or bank account the expense was paid from.")
        if mode == PaymentMode.ROUTE_CASH:
            if not cleaned.get("load"):
                self.add_error("load", "Choose the load whose cash paid this expense.")
            if category is not None and not category.allowed_on_route:
                self.add_error("category", f"{category} expenses cannot be paid from route cash.")
        if mode != PaymentMode.PAID:
            cleaned["paid_from"] = None
        if mode != PaymentMode.ROUTE_CASH:
            cleaned["load"] = None
        return cleaned


class PayExpenseForm(AccessibleErrorsMixin, forms.Form):
    paid_from = forms.ModelChoiceField(
        label="Paid from", queryset=Account.objects.filter(is_cash=True, active=True).order_by("code")
    )
    payment_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate)

    def header_fields(self):
        return [self["paid_from"], self["payment_date"]]

    def tables(self):
        return []
