from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
)
from apps.core.documents import Action, DocumentActionView, DocumentDetailView, Section, link
from apps.core.formats import show_date, show_datetime

from .forms import AssignmentForm, CalculateForm, PlanForm, RuleFormSet
from .models import CalculationStatus, CommissionAssignment, CommissionCalculation, CommissionPlan
from .services import CommissionError, approve_calculation, calculate, calculate_period, plain

VIEW_ALL = "commission.view_all_commission"


def when(value) -> str:
    return show_datetime(value) if value else ""


def visible_calculations(user):
    """Salesmen see only their own commission; office roles see everyone's."""
    calculations = CommissionCalculation.objects.select_related("employee", "period")
    if user.has_perm(VIEW_ALL):
        return calculations
    return calculations.filter(employee__user=user)


# ---- Plans and assignments ------------------------------------------------------------------


class PlanViewMixin:
    model = CommissionPlan
    form_class = PlanForm
    formset_class = RuleFormSet
    formset_title = "Rules"
    formset_item_name = "rule"
    formset_hint = (
        "Percent rules pay a share of the basis, per-unit rules pay per unit, and a target bonus is paid "
        "once when the period total is in its range. When rules overlap, the lowest priority number wins. "
        "Save and edit again to add more rules."
    )
    url_namespace = "commission"
    url_prefix = "plan"
    nav_key = "commission"


class PlanListView(PlanViewMixin, RecordListView):
    back_link = ("Commission", "commission:calculation_list", "commission.view_commissioncalculation")
    title = "Commission plans"
    related_links = (
        ("Plan assignments", "commission:assignment_list", "commission.view_commissionassignment"),
    )
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Based on", "get_basis_display"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name")
    filters = (ACTIVE_FILTER,)


class PlanCreateView(PlanViewMixin, RecordCreateView):
    pass


class PlanUpdateView(PlanViewMixin, RecordUpdateView):
    pass


class AssignmentViewMixin:
    model = CommissionAssignment
    form_class = AssignmentForm
    url_namespace = "commission"
    url_prefix = "assignment"
    nav_key = "commission"


class AssignmentListView(AssignmentViewMixin, RecordListView):
    back_link = ("Commission plans", "commission:plan_list", "commission.view_commissionplan")
    title = "Plan assignments"
    add_label = "Assign plan"
    columns = (
        Column("Salesman", "employee.full_name"),
        Column("Plan", "plan.name"),
        Column("From", "effective_from"),
        Column("To", "effective_to"),
    )
    search_fields = ("employee__full_name", "plan__name")
    select_related = ("employee", "plan")


class AssignmentCreateView(AssignmentViewMixin, RecordCreateView):
    pass


class AssignmentUpdateView(AssignmentViewMixin, RecordUpdateView):
    pass


# ---- Calculations ---------------------------------------------------------------------------


class CalculationListView(RecordListView):
    date_field = "period__end_date"
    date_until_field = "period__start_date"
    model = CommissionCalculation
    url_namespace = "commission"
    url_prefix = "calculation"
    nav_key = "commission"
    title = "Commission"
    row_opens_detail = True
    add_label = "Calculate commission"
    related_links = (("Plans", "commission:plan_list", "commission.view_commissionplan"),)
    columns = (
        Column("Calculation", "calculation_number"),
        Column("Period", "period.name"),
        Column("Salesman", "employee.full_name"),
        Column("Amount", "amount", money),
        Column("Status", "get_status_display"),
    )
    search_fields = ("calculation_number", "employee__full_name")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *CalculationStatus.choices),
            lookups={value: Q(status=value) for value in CalculationStatus.values},
        ),
    )

    def base_queryset(self):
        return visible_calculations(self.request.user)


class CalculateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "commission.add_commissioncalculation"
    template_name = "documents/posting_form.html"

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "commission",
                "heading": "Calculate commission",
                "intro": "Calculates every salesman on a plan for the period. Draft calculations are "
                "recalculated; approved ones are left as they are.",
                "back_url": reverse("commission:calculation_list"),
                "back_label": "Commission",
                "submit_label": "Calculate",
            },
            status=status,
        )

    def get(self, request):
        return self.render_form(CalculateForm())

    def post(self, request):
        form = CalculateForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        results = calculate_period(form.cleaned_data["period"], user=request.user, request=request)
        messages.success(request, f"{len(results)} commission calculation(s) updated.")
        return HttpResponseRedirect(reverse("commission:calculation_list"))


class CalculationDetailView(DocumentDetailView):
    model = CommissionCalculation
    nav_key = "commission"
    list_url_name = "commission:calculation_list"
    list_label = "Commission"

    def get_queryset(self):
        return visible_calculations(self.request.user)

    def status(self):
        approved = self.object.status == CalculationStatus.APPROVED
        return self.object.get_status_display(), "ok" if approved else "warn"

    def document_fields(self):
        calculation = self.object
        item = calculation.payroll_item
        return [
            ("Salesman", str(calculation.employee)),
            ("Period", calculation.period.name),
            ("Amount", money(calculation.amount)),
            ("Calculated by", f"{calculation.calculated_by} on {when(calculation.calculated_at)}"),
            (
                "Approved by",
                f"{calculation.approved_by} on {when(calculation.approved_at)}"
                if calculation.approved_by
                else "",
            ),
            (
                "Paid in payroll",
                link(item.payroll.payroll_number, reverse("payroll:payroll_detail", args=[item.payroll_id]))
                if item and self.request.user.has_perm("payroll.view_payroll")
                else (item.payroll.payroll_number if item else ""),
            ),
        ]

    def document_sections(self):
        rows = [
            [
                show_date(line.source_date) if line.source_date else "",
                line.description,
                line.rule_text,
                f"{line.basis_amount:,.2f}",
                plain(line.rate) if line.rate else "",
                f"{line.amount:,.2f}",
            ]
            for line in self.object.lines.all()
        ]
        return [
            Section(
                "How it was calculated",
                ["Date", "Source", "Rule", "Basis", "Rate", "Amount"],
                rows,
                empty="No commissionable transactions.",
                footer=["", "Total", "", "", "", f"{self.object.amount:,.2f}"],
                numeric_from=3,
            )
        ]

    def document_actions(self):
        calculation, user = self.object, self.request.user
        if calculation.status != CalculationStatus.DRAFT:
            return []
        actions = []
        if user.has_perm("commission.change_commissioncalculation"):
            actions.append(
                Action(
                    "Recalculate",
                    reverse("commission:calculation_recalculate", args=[calculation.pk]),
                    style="outline",
                )
            )
        if user.has_perm("commission.approve_commissioncalculation"):
            actions.append(
                Action("Approve", reverse("commission:calculation_approve", args=[calculation.pk]))
            )
        return actions


class RecalculateView(DocumentActionView):
    model = CommissionCalculation
    permission_required = "commission.change_commissioncalculation"
    errors = (CommissionError,)
    success_message = "{document.calculation_number} recalculated."
    detail_url_name = "commission:calculation_detail"

    def perform(self, document, reason):
        return calculate(document.employee, document.period, user=self.request.user, request=self.request)


class ApproveView(DocumentActionView):
    model = CommissionCalculation
    permission_required = "commission.approve_commissioncalculation"
    errors = (CommissionError,)
    success_message = "{document.calculation_number} approved."
    detail_url_name = "commission:calculation_detail"

    def perform(self, document, reason):
        return approve_calculation(document, user=self.request.user, request=self.request)
