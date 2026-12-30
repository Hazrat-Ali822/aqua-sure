from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Count, Q, Sum
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import TemplateView

from apps.accounting.models import JournalEntry
from apps.accounting.services import source_key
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
    Section,
    Step,
    link,
)
from apps.core.formats import show_date, show_datetime

from .forms import (
    AdvanceForm,
    PayPayrollForm,
    PayrollEditForm,
    PeriodForm,
    SalaryComponentForm,
    SalaryStructureLineForm,
)
from .models import (
    AdvanceStatus,
    Payroll,
    PayrollPeriod,
    PayrollStatus,
    SalaryAdvance,
    SalaryComponent,
    SalaryStructureLine,
)
from .services import (
    PayrollError,
    approve_payroll,
    open_period,
    open_recoverables,
    pay_payroll,
    prepare_payrolls,
    rebuild_draft,
    record_advance,
    update_draft,
)


def date_text(value) -> str:
    return show_date(value) if value else ""


def when(value) -> str:
    return show_datetime(value) if value else ""


def amount(value) -> str:
    return f"{value:,.2f}"


def journal_link(document, event: str = ""):
    entry = JournalEntry.objects.filter(posting_key=source_key(document, event)).first()
    return link(entry.entry_number, reverse("accounting:journal_detail", args=[entry.pk])) if entry else ""


class SimplePostingView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """A one-form page on the shared posting template."""

    template_name = "documents/posting_form.html"
    nav_key = "payroll"
    heading = ""
    intro = ""
    submit_label = "Save"

    def back(self) -> tuple[str, str]:
        raise NotImplementedError

    def render_form(self, form, status=200):
        back_url, back_label = self.back()
        return self.render_to_response(
            {
                "form": form,
                "nav_key": self.nav_key,
                "heading": self.heading,
                "intro": self.intro,
                "back_url": back_url,
                "back_label": back_label,
                "submit_label": self.submit_label,
            },
            status=status,
        )


# ---- Salary components and structures --------------------------------------------------------------------


class ComponentViewMixin:
    model = SalaryComponent
    form_class = SalaryComponentForm
    url_namespace = "payroll"
    url_prefix = "component"
    nav_key = "salary"


class ComponentListView(ComponentViewMixin, RecordListView):
    back_link = ("Salary", "payroll:structure_list", "payroll.view_salarystructureline")
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Type", "get_component_type_display"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name")
    filters = (ACTIVE_FILTER,)


class ComponentCreateView(ComponentViewMixin, RecordCreateView):
    pass


class ComponentUpdateView(ComponentViewMixin, RecordUpdateView):
    pass


class StructureViewMixin:
    model = SalaryStructureLine
    form_class = SalaryStructureLineForm
    url_namespace = "payroll"
    url_prefix = "structure"
    nav_key = "salary"


class StructureListView(StructureViewMixin, RecordListView):
    title = "Salary setup"
    description = "Each employee's monthly pay, part by part, with the date each amount starts."
    related_links = (("Salary components", "payroll:component_list", "payroll.view_salarycomponent"),)
    add_label = "New salary line"
    columns = (
        Column("Employee", "employee.full_name"),
        Column("Component", "component.name"),
        Column("Monthly amount", "amount", money),
        Column("From", "effective_from"),
        Column("To", "effective_to"),
    )
    search_fields = ("employee__full_name", "employee__employee_code", "component__name")
    select_related = ("employee", "component")

    @property
    def filters(self):
        today = timezone.localdate()
        return (
            ListFilter(
                name="current",
                label="Show",
                options=(("current", "In effect today"), ("all", "All")),
                lookups={"current": Q(effective_to__isnull=True) | Q(effective_to__gte=today)},
                default="current",
            ),
        )


class StructureCreateView(StructureViewMixin, RecordCreateView):
    pass


class StructureUpdateView(StructureViewMixin, RecordUpdateView):
    pass


# ---- Advances --------------------------------------------------------------------


class AdvanceListView(RecordListView):
    date_field = "advance_date"
    model = SalaryAdvance
    url_namespace = "payroll"
    url_prefix = "advance"
    nav_key = "advances"
    title = "Advances"
    row_opens_detail = True
    add_label = "New advance"
    columns = (
        Column("Advance", "advance_number"),
        Column("Date", "advance_date"),
        Column("Employee", "employee.full_name"),
        Column("Amount", "amount", money),
        Column("Recovered", "recovered_amount", money),
        Column("Status", "get_status_display"),
    )
    search_fields = ("advance_number", "employee__full_name")
    select_related = ("employee",)
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *AdvanceStatus.choices),
            lookups={value: Q(status=value) for value in AdvanceStatus.values},
        ),
    )


class AdvanceCreateView(SimplePostingView):
    permission_required = "payroll.add_salaryadvance"
    nav_key = "advances"
    heading = "Pay salary advance"
    intro = "The advance is paid now and recovered through later payrolls."
    submit_label = "Pay advance"

    def back(self):
        return reverse("payroll:advance_list"), "Advances"

    def get(self, request):
        return self.render_form(AdvanceForm())

    def post(self, request):
        form = AdvanceForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        data = form.cleaned_data
        try:
            advance = record_advance(
                employee=data["employee"],
                amount=data["amount"],
                advance_date=data["advance_date"],
                paid_from=data["paid_from"],
                reason=data["reason"],
                user=request.user,
                submission_key=data["submission_key"],
                request=request,
            )
        except PayrollError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Advance {advance.advance_number} paid.")
        return HttpResponseRedirect(reverse("payroll:advance_detail", args=[advance.pk]))


class AdvanceDetailView(DocumentDetailView):
    model = SalaryAdvance
    nav_key = "advances"
    list_url_name = "payroll:advance_list"

    def status(self):
        return self.object.get_status_display(), "warn" if self.object.status == AdvanceStatus.OPEN else "ok"

    def document_fields(self):
        advance = self.object
        return [
            ("Employee", str(advance.employee)),
            ("Date", date_text(advance.advance_date)),
            ("Amount", money(advance.amount)),
            ("Recovered", money(advance.recovered_amount)),
            ("Outstanding", money(advance.outstanding)),
            ("Paid from", str(advance.paid_from)),
            ("Reason", advance.reason),
            ("Paid by", f"{advance.paid_by} on {when(advance.created_at)}"),
            ("Journal entry", journal_link(advance)),
        ]

    def document_sections(self):
        rows = [
            [
                link(item.payroll.payroll_number, reverse("payroll:payroll_detail", args=[item.payroll_id])),
                item.payroll.get_status_display(),
                amount(item.amount),
            ]
            for item in self.object.recoveries.select_related("payroll")
        ]
        return [
            Section("Recoveries", ["Payroll", "Status", "Amount"], rows, empty="None yet.", numeric_from=2)
        ]


# ---- Periods (payroll register) --------------------------------------------------------------------


class PeriodListView(RecordListView):
    date_field = "end_date"
    date_until_field = "start_date"
    model = PayrollPeriod
    url_namespace = "payroll"
    url_prefix = "period"
    nav_key = "payroll"
    title = "Salaries"
    description = "One line per month. Open a month to see each employee's salary."
    row_opens_detail = True
    add_label = "New month of salaries"
    columns = (
        Column("Period", "name"),
        Column("Payrolls", "payroll_count"),
        Column("Net pay", "net_total", money),
    )

    def base_queryset(self):
        return PayrollPeriod.objects.annotate(
            payroll_count=Count("payrolls"), net_total=Sum("payrolls__net_pay")
        ).order_by("-start_date")


class PeriodCreateView(SimplePostingView):
    permission_required = "payroll.add_payrollperiod"
    heading = "New month of salaries"
    submit_label = "Open period"

    def back(self):
        return reverse("payroll:period_list"), "Salaries"

    def get(self, request):
        return self.render_form(PeriodForm(initial={"month": timezone.localdate()}))

    def post(self, request):
        form = PeriodForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        period = open_period(form.cleaned_data["month"], user=request.user)
        return HttpResponseRedirect(reverse("payroll:period_detail", args=[period.pk]))


class PeriodDetailView(DocumentDetailView):
    model = PayrollPeriod
    nav_key = "payroll"
    list_url_name = "payroll:period_list"
    list_label = "Salaries"

    def payrolls(self):
        return self.object.payrolls.select_related("employee").order_by("employee__full_name")

    def document_fields(self):
        period = self.object
        totals = period.payrolls.aggregate(
            earnings=Sum("total_earnings"), deductions=Sum("total_deductions"), net=Sum("net_pay")
        )
        return [
            ("From", date_text(period.start_date)),
            ("To", date_text(period.end_date)),
            ("Total earnings", money(totals["earnings"] or 0)),
            ("Total deductions", money(totals["deductions"] or 0)),
            ("Total net pay", money(totals["net"] or 0)),
        ]

    def document_sections(self):
        rows = [
            [
                link(payroll.payroll_number, reverse("payroll:payroll_detail", args=[payroll.pk])),
                payroll.employee.full_name,
                payroll.get_status_display(),
                amount(payroll.total_earnings),
                amount(payroll.total_deductions),
                amount(payroll.net_pay),
            ]
            for payroll in self.payrolls()
        ]
        return [
            Section(
                "Payroll register",
                ["Payroll", "Employee", "Status", "Earnings", "Deductions", "Net pay"],
                rows,
                empty="No payrolls yet. Prepare them from the salary structures.",
                numeric_from=3,
            )
        ]

    def next_step(self):
        return "Press Prepare payrolls to make a salary slip for each employee, then approve and pay each."

    def document_actions(self):
        if self.request.user.has_perm("payroll.add_payroll"):
            return [Action("Prepare payrolls", reverse("payroll:period_prepare", args=[self.object.pk]))]
        return []


class PeriodPrepareView(DocumentActionView):
    model = PayrollPeriod
    permission_required = "payroll.add_payroll"
    errors = (PayrollError,)
    success_message = "Payrolls prepared for {document.name}."
    detail_url_name = "payroll:period_detail"

    def perform(self, document, reason):
        created = prepare_payrolls(document, user=self.request.user, request=self.request)
        if not created:
            messages.info(
                self.request, "Every current employee with a salary structure already has a payroll."
            )
        return document


# ---- Payrolls --------------------------------------------------------------------


class PayrollListView(RecordListView):
    date_field = "period__end_date"
    date_until_field = "period__start_date"
    model = Payroll
    url_namespace = "payroll"
    url_prefix = "payroll"
    nav_key = "payroll"
    title = "Payrolls"
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Payroll", "payroll_number"),
        Column("Period", "period.name"),
        Column("Employee", "employee.full_name"),
        Column("Net pay", "net_pay", money),
        Column("Status", "get_status_display"),
    )
    search_fields = ("payroll_number", "employee__full_name", "employee__employee_code")
    select_related = ("employee", "period")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *PayrollStatus.choices),
            lookups={value: Q(status=value) for value in PayrollStatus.values},
        ),
    )


class PayrollDetailView(DocumentDetailView):
    model = Payroll
    nav_key = "payroll"
    list_url_name = "payroll:payroll_list"

    def get_queryset(self):
        return Payroll.objects.select_related("employee", "period", "paid_from")

    def status(self):
        tone = {PayrollStatus.DRAFT: "warn", PayrollStatus.APPROVED: "warn", PayrollStatus.PAID: "ok"}
        return self.object.get_status_display(), tone[self.object.status]

    def flow_steps(self):
        status = self.object.status
        approved = status != PayrollStatus.DRAFT
        paid = status == PayrollStatus.PAID
        return [
            Step("Prepare the salary", STEP_DONE),
            Step("Approve", STEP_DONE if approved else STEP_NOW),
            Step("Pay", STEP_DONE if paid else (STEP_NOW if approved else STEP_LATER)),
        ]

    def inline_forms(self):
        """Pay the salary on this page, not on another screen."""
        payroll = self.object
        if payroll.status != PayrollStatus.APPROVED or not self.request.user.has_perm("payroll.pay_payroll"):
            return []
        return [
            InlineForm(
                "Pay",
                f"Net pay {money(payroll.net_pay)} to {payroll.employee.full_name}.",
                PayPayrollForm(auto_id="pay_%s"),
                reverse("payroll:payroll_pay", args=[payroll.pk]),
                "documents/_inline_posting_fields.html",
                "Save payment",
                css_id="pay-salary",
            )
        ]

    def next_step(self):
        return {
            PayrollStatus.DRAFT: "Check the amounts and deductions, then press Approve.",
            PayrollStatus.APPROVED: "Fill in the Pay form below when you hand over the salary.",
            PayrollStatus.PAID: "Done. This salary is paid.",
        }[self.object.status]

    def document_fields(self):
        payroll = self.object
        return [
            ("Employee", str(payroll.employee)),
            ("Period", link(payroll.period.name, reverse("payroll:period_detail", args=[payroll.period_id]))),
            ("Earnings", money(payroll.total_earnings)),
            ("Deductions", money(payroll.total_deductions)),
            ("Net pay", money(payroll.net_pay)),
            ("Prepared by", f"{payroll.prepared_by} on {when(payroll.created_at)}"),
            (
                "Approved by",
                f"{payroll.approved_by} on {when(payroll.approved_at)}" if payroll.approved_by else "",
            ),
            ("Payroll journal", journal_link(payroll)),
            (
                "Paid",
                f"{date_text(payroll.payment_date)} from {payroll.paid_from} by {payroll.paid_by}"
                if payroll.status == PayrollStatus.PAID
                else "",
            ),
            ("Payment journal", journal_link(payroll, "payment")),
        ]

    def document_sections(self):
        earnings, deductions = [], []
        for item in self.object.items.all():
            row = [item.get_category_display(), item.description, amount(item.amount)]
            (earnings if item.is_earning else deductions).append(row)
        return [
            Section(
                "Earnings",
                ["Kind", "Description", "Amount"],
                earnings,
                footer=["Total", "", amount(self.object.total_earnings)],
                numeric_from=2,
            ),
            Section(
                "Deductions",
                ["Kind", "Description", "Amount"],
                deductions,
                empty="No deductions.",
                footer=["Total", "", amount(self.object.total_deductions)],
                numeric_from=2,
            ),
        ]

    def document_actions(self):
        payroll, user = self.object, self.request.user
        actions = []
        if payroll.is_draft:
            if user.has_perm("payroll.change_payroll"):
                actions += [
                    Action(
                        "Edit",
                        reverse("payroll:payroll_edit", args=[payroll.pk]),
                        method="get",
                        style="outline",
                    ),
                    Action(
                        "Refresh from salary structure",
                        reverse("payroll:payroll_rebuild", args=[payroll.pk]),
                        style="outline",
                    ),
                ]
            if user.has_perm("payroll.approve_payroll"):
                actions.append(Action("Approve", reverse("payroll:payroll_approve", args=[payroll.pk])))
        return actions


class PayrollRebuildView(DocumentActionView):
    model = Payroll
    permission_required = "payroll.change_payroll"
    errors = (PayrollError,)
    success_message = "{document.payroll_number} refreshed from the salary structure."
    detail_url_name = "payroll:payroll_detail"

    def perform(self, document, reason):
        return rebuild_draft(document, user=self.request.user, request=self.request)


class PayrollApproveView(DocumentActionView):
    model = Payroll
    permission_required = "payroll.approve_payroll"
    errors = (PayrollError,)
    success_message = "{document.payroll_number} approved."
    detail_url_name = "payroll:payroll_detail"

    def perform(self, document, reason):
        return approve_payroll(document, user=self.request.user, request=self.request)


class PayrollDocumentView(SimplePostingView):
    @cached_property
    def payroll(self) -> Payroll:
        # Loaded on first use, after the sign-in and permission checks, so a visitor without
        # access cannot tell which payroll numbers exist.
        return get_object_or_404(Payroll.objects.select_related("employee", "period"), pk=self.kwargs["pk"])

    def back(self):
        return reverse("payroll:payroll_detail", args=[self.payroll.pk]), self.payroll.payroll_number

    def detail(self):
        return HttpResponseRedirect(reverse("payroll:payroll_detail", args=[self.payroll.pk]))


class PayrollEditView(PayrollDocumentView):
    permission_required = "payroll.change_payroll"
    submit_label = "Save payroll"

    @property
    def heading(self):
        return f"Edit payroll {self.payroll.payroll_number}"

    @property
    def intro(self):
        return f"{self.payroll.employee.full_name}, {self.payroll.period.name}."

    def make_form(self):
        shortages, advances = open_recoverables(self.payroll.employee)
        data = self.request.POST if self.request.method == "POST" else None
        return PayrollEditForm(data, payroll=self.payroll, shortages=shortages, advances=advances)

    def get(self, request, pk):
        if not self.payroll.is_draft:
            return self.detail()
        return self.render_form(self.make_form())

    def post(self, request, pk):
        if not self.payroll.is_draft:
            messages.error(request, "Only a draft payroll can be edited.")
            return self.detail()
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            update_draft(
                self.payroll,
                amounts=form.amounts(),
                new_lines=form.new_lines,
                shortage_recoveries=form.recoveries("shortage"),
                advance_recoveries=form.recoveries("advance"),
                user=request.user,
                request=request,
            )
        except PayrollError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"{self.payroll.payroll_number} saved.")
        return self.detail()


class PayrollPayView(PayrollDocumentView):
    permission_required = "payroll.pay_payroll"
    submit_label = "Save payment"

    @property
    def heading(self):
        return f"Pay {self.payroll.payroll_number}"

    @property
    def intro(self):
        return f"Net pay {money(self.payroll.net_pay)} to {self.payroll.employee.full_name}."

    def get(self, request, pk):
        if self.payroll.status != PayrollStatus.APPROVED:
            return self.detail()
        return self.render_form(PayPayrollForm())

    def post(self, request, pk):
        if self.payroll.status == PayrollStatus.PAID:
            # A second click after the payment went through.
            return self.detail()
        form = PayPayrollForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            pay_payroll(
                self.payroll,
                paid_from=form.cleaned_data["paid_from"],
                payment_date=form.cleaned_data["payment_date"],
                user=request.user,
                request=request,
            )
        except PayrollError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"{self.payroll.payroll_number} paid.")
        return self.detail()
