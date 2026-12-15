from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.accounting.models import Account, AccountType
from apps.core.forms import AccessibleErrorsMixin, MasterDataForm

from .models import Expense, ExpenseCategory, PaymentMode
from .services import ROUTE_EXPENSE_LOAD_STATUSES, add_expense_type, other_expenses_account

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
    # Choose a type of expense from the list, or type one that is not there yet.
    new_category = forms.CharField(
        label="Or type a new type of expense",
        max_length=120,
        required=False,
        help_text="For a type that is not in the list. It is counted under Other expenses.",
    )
    field_order = ["category", "new_category"]

    class Meta:
        model = Expense
        fields = [
            "category",
            "expense_date",
            "description",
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
            "amount": "Amount (PKR)",
            "payment_mode": "How it was paid",
            "paid_from": "Paid from (cash or bank)",
            "load": "Salesman load",
            "receipt_reference": "Bill or receipt number",
        }

    note = "The expense posts nothing until it is approved. Approved expenses cannot be edited."

    def __init__(self, *args, can_add_type=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.created_category = None
        self.fields["category"].required = False
        self.fields["category"].help_text = "Choose one, or type a new one in the next box."
        if not can_add_type:
            del self.fields["new_category"]
            self.fields["category"].required = True
            self.fields["category"].help_text = ""
        self.limit_to_active("category")
        self.limit_choices("paid_from", Q(is_cash=True, active=True))
        self.limit_choices("load", Q(status__in=ROUTE_EXPENSE_LOAD_STATUSES))
        self.fields["load"].queryset = self.fields["load"].queryset.select_related("salesman")
        self.fields["load"].label_from_instance = lambda load: (
            f"{load.load_number} ({load.salesman.full_name})"
        )
        self.fields["paid_from"].help_text = "Only for expenses paid now."
        self.fields["load"].help_text = "Only for expenses paid from a salesman's route cash."
        # Each box is shown only while "How it was paid" needs it (app.js); the server ignores the other.
        self.fields["paid_from"].show_when = f"payment_mode:{PaymentMode.PAID}"
        self.fields["load"].show_when = f"payment_mode:{PaymentMode.ROUTE_CASH}"
        self.initial.setdefault("expense_date", timezone.localdate())

    def clean_new_category(self):
        return " ".join(self.cleaned_data["new_category"].split())

    def clean_type_of_expense(self, cleaned):
        """One of: a type chosen from the list, or a new one typed (an existing name is reused)."""
        category, typed = cleaned.get("category"), cleaned.get("new_category", "")
        if category and typed:
            self.add_error("new_category", "Choose a type from the list or type a new one, not both.")
        elif not category and not typed:
            self.add_error("category", "Choose a type of expense, or type a new one.")
        elif typed:
            same = ExpenseCategory.objects.filter(name__iexact=typed).first()
            if same is not None and not same.active:
                self.add_error("new_category", f"“{same}” is switched off. Type another name.")
            elif same is not None:
                cleaned["category"] = same
            elif other_expenses_account() is None:
                self.add_error("new_category", "A new type cannot be added yet. Choose one from the list.")

    def save(self, commit=True):
        typed = self.cleaned_data.get("new_category", "")
        if typed and not self.cleaned_data.get("category") and commit:
            self.created_category = add_expense_type(typed)
            self.instance.category = self.created_category
        return super().save(commit=commit)

    def clean(self):
        cleaned = super().clean()
        self.clean_type_of_expense(cleaned)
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
            elif category is None and cleaned.get("new_category"):
                self.add_error(
                    "new_category",
                    "A new type cannot be paid from route cash until the accountant allows it "
                    "under Types of expense.",
                )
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
