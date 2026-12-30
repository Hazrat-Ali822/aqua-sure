from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.functional import cached_property
from django.views.generic import TemplateView

from apps.accounting.models import JournalEntry
from apps.accounting.services import source_key
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
)
from apps.core.documents import (
    STEP_DONE,
    STEP_LATER,
    STEP_NOW,
    Action,
    DocumentActionView,
    DocumentDetailView,
    InlineForm,
    Step,
    link,
)
from apps.core.formats import show_date, show_datetime

from .forms import ExpenseCategoryForm, ExpenseForm, PayExpenseForm
from .models import Expense, ExpenseCategory, ExpenseStatus, PaymentMode
from .services import ExpenseError, approve_expense, assign_expense_number, cancel_expense, pay_expense


def date_text(value) -> str:
    return show_date(value) if value else ""


def when(value) -> str:
    return show_datetime(value) if value else ""


def journal_link(document, event: str = ""):
    entry = JournalEntry.objects.filter(posting_key=source_key(document, event)).first()
    return link(entry.entry_number, reverse("accounting:journal_detail", args=[entry.pk])) if entry else ""


# ---- Categories --------------------------------------------------------------------


class CategoryViewMixin:
    model = ExpenseCategory
    form_class = ExpenseCategoryForm
    url_namespace = "expenses"
    url_prefix = "category"
    nav_key = "expenses"
    title = "Types of expense"
    record_name = "type of expense"


class CategoryListView(CategoryViewMixin, RecordListView):
    add_label = "New type of expense"
    back_link = ("Expenses", "expenses:expense_list", "expenses.view_expense")
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Expense account", "expense_account"),
        Column("Route cash", "allowed_on_route"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name")
    select_related = ("expense_account",)
    filters = (ACTIVE_FILTER,)


class CategoryCreateView(CategoryViewMixin, RecordCreateView):
    pass


class CategoryUpdateView(CategoryViewMixin, RecordUpdateView):
    pass


# ---- Expenses --------------------------------------------------------------------


def payment_text(expense: Expense) -> str:
    if expense.payment_mode == PaymentMode.ROUTE_CASH and expense.load_id:
        return f"Route cash, load {expense.load.load_number}"
    if expense.payment_mode == PaymentMode.UNPAID:
        return "Paid later" if expense.is_paid else "Payable"
    return expense.get_payment_mode_display()


class ExpenseViewMixin:
    model = Expense
    form_class = ExpenseForm
    url_namespace = "expenses"
    url_prefix = "expense"
    nav_key = "expenses"
    success_to_detail = True

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["can_add_type"] = self.request.user.has_perm("expenses.add_expensecategory")
        return kwargs

    def save_all(self, form, formset):
        self.expense_form = form
        return super().save_all(form, formset)

    def after_save(self, formset):
        made = getattr(self.expense_form, "created_category", None)
        if made is not None:
            record_event(
                AuditEvent.Action.RECORD_CREATED,
                actor=self.request.user,
                request=self.request,
                obj=made,
                details={"added_from": "the expense form", "expense_account": str(made.expense_account)},
            )
            messages.info(
                self.request,
                f"New type of expense “{made}” added, counted under {made.expense_account}. "
                "The accountant can change that under Types of expense.",
            )


class ExpenseListView(ExpenseViewMixin, RecordListView):
    date_field = "expense_date"
    row_opens_detail = True
    add_label = "New expense"
    related_links = (("Types of expense", "expenses:category_list", "expenses.view_expensecategory"),)
    columns = (
        Column("Expense", "expense_number"),
        Column("Date", "expense_date"),
        Column("Type of expense", "category.name"),
        Column("Description", "description"),
        Column("Amount", "amount", money),
        Column("Payment", payment_text),
        Column("Status", "get_status_display"),
    )
    search_fields = ("expense_number", "description", "payee", "receipt_reference")
    select_related = ("category", "load")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *ExpenseStatus.choices, ("payable", "Approved, not yet paid")),
            lookups={
                **{value: Q(status=value) for value in ExpenseStatus.values},
                "payable": Q(status=ExpenseStatus.APPROVED, is_paid=False),
            },
        ),
    )


class ExpenseApprovalMixin:
    approve_permission = "expenses.approve_expense"
    approve_errors = (ExpenseError,)

    def approve(self, obj):
        approve_expense(obj, user=self.request.user, request=self.request)


class ExpenseCreateView(ExpenseApprovalMixin, ExpenseViewMixin, RecordCreateView):
    def prepare_instance(self, instance):
        instance.created_by = self.request.user
        assign_expense_number(instance)

    def heading(self):
        return "Record expense"


class ExpenseUpdateView(ExpenseApprovalMixin, ExpenseViewMixin, RecordUpdateView):
    def can_edit(self, obj):
        return obj.is_draft

    def save_all(self, form, formset):
        # Lock the row and check it is still a draft, so an approval that lands while this form
        # is being saved cannot be overwritten back to draft. Approval takes the same lock.
        with transaction.atomic():
            current = Expense.objects.select_for_update().get(pk=self.object.pk)
            if not current.is_draft:
                messages.error(self.request, f"{current.expense_number} was approved or cancelled meanwhile.")
                return HttpResponseRedirect(reverse("expenses:expense_detail", args=[current.pk]))
            return super().save_all(form, formset)


class ExpenseDetailView(DocumentDetailView):
    model = Expense
    nav_key = "expenses"
    list_url_name = "expenses:expense_list"

    def get_queryset(self):
        return Expense.objects.select_related("category__expense_account", "paid_from", "load__salesman")

    def status(self):
        expense = self.object
        if expense.status == ExpenseStatus.APPROVED:
            return ("Approved, paid", "ok") if expense.is_paid else ("Approved, payable", "warn")
        if expense.status == ExpenseStatus.CANCELLED:
            return "Cancelled", "muted"
        return "Draft", "warn"

    def flow_steps(self):
        expense = self.object
        if expense.status == ExpenseStatus.CANCELLED:
            return []
        approved = expense.status == ExpenseStatus.APPROVED
        paid = approved and expense.is_paid
        return [
            Step("Write the expense", STEP_DONE),
            Step("Approve", STEP_DONE if approved else STEP_NOW),
            Step("Pay", STEP_DONE if paid else (STEP_NOW if approved else STEP_LATER)),
        ]

    def next_step(self):
        expense = self.object
        if expense.status == ExpenseStatus.DRAFT:
            return "Check the amount, then press Approve."
        if expense.status == ExpenseStatus.APPROVED:
            return (
                "Done. This expense is paid."
                if expense.is_paid
                else "Fill in the Pay form below when you pay it."
            )
        return ""

    def document_fields(self):
        expense = self.object
        fields = [
            ("Type of expense", f"{expense.category} ({expense.category.expense_account})"),
            ("Date", date_text(expense.expense_date)),
            ("Description", expense.description),
            ("Amount", money(expense.amount)),
            ("Payment", payment_text(expense)),
        ]
        if expense.payee:  # entered before "Paid to" was taken off the form
            fields.insert(3, ("Payee", expense.payee))
        if expense.payment_mode == PaymentMode.ROUTE_CASH and expense.load_id:
            fields.append(
                (
                    "Load",
                    link(
                        f"{expense.load.load_number} ({expense.load.salesman.full_name})",
                        reverse("route_sales:load_detail", args=[expense.load_id]),
                    ),
                )
            )
        fields += [
            ("Paid from", str(expense.paid_from) if expense.paid_from else ""),
            ("Paid on", date_text(expense.paid_date)),
            ("Bill or receipt number", expense.receipt_reference),
            ("Recorded by", f"{expense.created_by} on {when(expense.created_at)}"),
            (
                "Approved by",
                f"{expense.approved_by} on {when(expense.approved_at)}" if expense.approved_by else "",
            ),
            ("Journal entry", journal_link(expense)),
        ]
        if expense.payment_mode == PaymentMode.UNPAID and expense.is_paid:
            fields.append(("Payment journal", journal_link(expense, "payment")))
        if expense.status == ExpenseStatus.CANCELLED:
            fields.append(
                (
                    "Cancelled",
                    f"{expense.cancelled_by} on {when(expense.cancelled_at)}: {expense.cancel_reason}",
                )
            )
        return fields

    def inline_forms(self):
        """Pay the expense on this page, not on another screen."""
        expense = self.object
        if not (
            expense.status == ExpenseStatus.APPROVED
            and not expense.is_paid
            and self.request.user.has_perm("expenses.pay_expense")
        ):
            return []
        return [
            InlineForm(
                "Pay",
                f"{expense.description}: {money(expense.amount)}.",
                PayExpenseForm(auto_id="pay_%s"),
                reverse("expenses:expense_pay", args=[expense.pk]),
                "documents/_inline_posting_fields.html",
                "Save payment",
                css_id="pay-expense",
            )
        ]

    def document_actions(self):
        expense, user = self.object, self.request.user
        actions = []
        if expense.is_draft:
            if user.has_perm("expenses.change_expense"):
                actions.append(
                    Action(
                        "Edit",
                        reverse("expenses:expense_update", args=[expense.pk]),
                        method="get",
                        style="outline",
                    )
                )
            if user.has_perm("expenses.approve_expense"):
                actions.append(Action("Approve", reverse("expenses:expense_approve", args=[expense.pk])))
            if user.has_perm("expenses.change_expense"):
                actions.append(
                    Action(
                        "Cancel expense",
                        reverse("expenses:expense_cancel", args=[expense.pk]),
                        style="outline",
                        needs_reason=True,
                    )
                )
        return actions


class ExpenseApproveView(DocumentActionView):
    model = Expense
    permission_required = "expenses.approve_expense"
    errors = (ExpenseError,)
    success_message = "Expense {document.expense_number} approved."
    detail_url_name = "expenses:expense_detail"

    def perform(self, document, reason):
        return approve_expense(document, user=self.request.user, request=self.request)


class ExpenseCancelView(DocumentActionView):
    model = Expense
    permission_required = "expenses.change_expense"
    errors = (ExpenseError,)
    success_message = "Expense {document.expense_number} cancelled."
    detail_url_name = "expenses:expense_detail"

    def perform(self, document, reason):
        return cancel_expense(document, user=self.request.user, reason=reason, request=self.request)


class ExpensePayView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "expenses.pay_expense"
    template_name = "documents/posting_form.html"

    @cached_property
    def expense(self) -> Expense:
        # Loaded on first use, after the sign-in and permission checks, so a visitor without
        # access cannot tell which expense numbers exist.
        return get_object_or_404(Expense, pk=self.kwargs["pk"])

    def render_form(self, form, status=200):
        expense = self.expense
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "expenses",
                "heading": f"Pay expense {expense.expense_number}",
                "intro": f"{expense.description}: {money(expense.amount)}.",
                "back_url": reverse("expenses:expense_detail", args=[expense.pk]),
                "back_label": expense.expense_number,
                "submit_label": "Save payment",
            },
            status=status,
        )

    def payable(self) -> bool:
        return self.expense.status == ExpenseStatus.APPROVED and not self.expense.is_paid

    def get(self, request, pk):
        if not self.payable():
            return HttpResponseRedirect(reverse("expenses:expense_detail", args=[pk]))
        return self.render_form(PayExpenseForm())

    def post(self, request, pk):
        if self.expense.is_paid:
            # A second click after the payment went through: show the expense.
            return HttpResponseRedirect(reverse("expenses:expense_detail", args=[pk]))
        form = PayExpenseForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            pay_expense(
                self.expense,
                paid_from=form.cleaned_data["paid_from"],
                payment_date=form.cleaned_data["payment_date"],
                user=request.user,
                request=request,
            )
        except ExpenseError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Expense {self.expense.expense_number} paid.")
        return HttpResponseRedirect(reverse("expenses:expense_detail", args=[pk]))
