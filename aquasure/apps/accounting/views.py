from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.crud import (
    ACTIVE_FILTER,
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    back_link_context,
    money,
)
from apps.core.documents import Action, DocumentActionView, DocumentDetailView, Section, link
from apps.core.formats import show_date, show_datetime
from apps.core.periods import period_links

from .forms import AccountForm, AsOfForm, DateRangeForm, LedgerForm, ManualJournalForm
from .models import (
    Account,
    AccountingPeriod,
    AccountType,
    EntryKind,
    JournalEntry,
    PeriodStatus,
    PostingAccount,
)
from .reconciliation import run_checks
from .reports import account_ledger, balance_sheet, profit_and_loss, trial_balance
from .services import (
    AccountingError,
    close_period,
    credit,
    debit,
    post_manual_journal,
    reopen_period,
    reverse_journal,
)

REPORTS_PERMISSION = "accounting.view_financial_reports"
LEDGER_ROW_LIMIT = 2000

SOURCE_DETAIL_URLS = {
    "purchases.purchasereceipt": "purchases:receipt_detail",
    "production.productionbatch": "production:batch_detail",
    "inventory.stockmovement": "inventory:movement_detail",
    "sales.salesinvoice": "sales:invoice_detail",
    "sales.salesreturn": "sales:return_detail",
    "payments.customerpayment": "payments:payment_detail",
    "payments.supplierpayment": "payments:supplier_payment_detail",
    "expenses.expense": "expenses:expense_detail",
    "payroll.payroll": "payroll:payroll_detail",
    "payroll.salaryadvance": "payroll:advance_detail",
    "route_sales.employeeshortage": "route_sales:shortage_detail",
    "accounting.journalentry": "accounting:journal_detail",
}


def date_text(value) -> str:
    return show_date(value) if value else ""


def when(value) -> str:
    return show_datetime(value) if value else ""


def amount(value) -> str:
    return f"{value:,.2f}" if value else ""


def source_link(entry: JournalEntry):
    """A link to the business document behind an entry, where it has a page."""
    if not entry.source_type:
        return ""
    if entry.source_type == "route_sales.salesmansettlement":
        from apps.route_sales.models import SalesmanSettlement

        load_id = (
            SalesmanSettlement.objects.filter(pk=entry.source_id).values_list("load_id", flat=True).first()
        )
        if load_id is None:
            return entry.source_number
        return link(entry.source_number, reverse("route_sales:load_detail", args=[load_id]))
    url_name = SOURCE_DETAIL_URLS.get(entry.source_type)
    if url_name is None:
        return entry.source_number
    try:
        return link(entry.source_number or entry.source_id, reverse(url_name, args=[entry.source_id]))
    except NoReverseMatch:
        return entry.source_number


# ---- Chart of accounts --------------------------------------------------------------------


class AccountViewMixin:
    model = Account
    form_class = AccountForm
    url_namespace = "accounting"
    url_prefix = "account"
    nav_key = "chart_of_accounts"


class AccountListView(AccountViewMixin, RecordListView):
    title = "Chart of accounts"
    paginate_by = 200
    columns = (
        Column("Code", "code"),
        Column("Name", "name"),
        Column("Type", "get_account_type_display"),
        Column("Sub-ledger", "get_party_type_display"),
        Column("Cash or bank", "is_cash"),
        Column("Kept by documents", "system_controlled"),
        Column("Active", "active"),
    )
    search_fields = ("code", "name")
    related_links = (("Posting rules", "accounting:posting_rules", "accounting.view_postingaccount"),)
    filters = (
        ACTIVE_FILTER,
        ListFilter(
            name="type",
            label="Type",
            options=(("", "All"), *AccountType.choices),
            lookups={value: Q(account_type=value) for value in AccountType.values},
        ),
    )


class AccountCreateView(AccountViewMixin, RecordCreateView):
    pass


class AccountUpdateView(AccountViewMixin, RecordUpdateView):
    pass


# ---- Shared page for read-only tables ----------------------------------------------------------------


class ReportView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    template_name = "accounting/report.html"
    permission_required = REPORTS_PERMISSION
    nav_key = ""
    title = ""
    form_class = None

    def get_form(self):
        return self.form_class(self.request.GET or None) if self.form_class else None

    def report(self, form) -> dict:
        """Return ``sections`` (list of Section) and optional ``intro``, ``alerts``, ``summary``."""
        return {}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = self.get_form()
        context.update({"nav_key": self.nav_key, "title": self.title, "form": form})
        context["back_link"] = back_link_context(self.request.user, getattr(self, "back_link", None))
        context.update(self.report(form))
        if isinstance(form, DateRangeForm):
            context["periods"] = period_links(self.request.GET, form.dates())
            context["custom"] = form.is_custom()
        return context


class PostingRuleListView(ReportView):
    permission_required = "accounting.view_postingaccount"
    nav_key = "chart_of_accounts"
    title = "Posting rules"
    back_link = ("Chart of accounts", "accounting:account_list", "accounting.view_account")

    def report(self, form):
        rows = [
            [
                mapping.get_key_display(),
                link(str(mapping.account), reverse("accounting:account_update", args=[mapping.account_id])),
            ]
            for mapping in PostingAccount.objects.select_related("account").order_by("account__code")
        ]
        return {
            "intro": "The account each business document posts to. The accountant should approve this map "
            "before go-live (SRS BR-010).",
            "sections": [Section("Rules", ["Posting rule", "Account"], rows)],
        }


# ---- Journals --------------------------------------------------------------------


class JournalListView(RecordListView):
    date_field = "entry_date"
    model = JournalEntry
    url_namespace = "accounting"
    url_prefix = "journal"
    nav_key = "journals"
    title = "Journal entries"
    row_opens_detail = True
    add_label = "Post manual journal"
    columns = (
        Column("Entry", "entry_number"),
        Column("Date", "entry_date"),
        Column("Description", "description"),
        Column("Made by", "get_kind_display"),
        Column("Source", "source_number"),
        Column("Amount", "total_amount", money),
    )
    search_fields = ("entry_number", "description", "source_number")
    filters = (
        ListFilter(
            name="kind",
            label="Made by",
            options=(("", "All"), *EntryKind.choices),
            lookups={value: Q(kind=value) for value in EntryKind.values},
        ),
    )


class JournalDetailView(DocumentDetailView):
    model = JournalEntry
    nav_key = "journals"
    list_url_name = "accounting:journal_list"
    list_label = "Journal entries"

    def get_queryset(self):
        return JournalEntry.objects.select_related("period", "posted_by", "reversal_of")

    def status(self):
        entry = self.object
        if hasattr(entry, "reversed_by"):
            return "Reversed", "muted"
        return "Posted", "ok"

    def document_fields(self):
        entry = self.object
        reversed_by = getattr(entry, "reversed_by", None)
        return [
            ("Date", date_text(entry.entry_date)),
            ("Period", f"{entry.period.name} ({entry.period.get_status_display().lower()})"),
            ("Made by", entry.get_kind_display()),
            ("Description", entry.description),
            ("Source document", source_link(entry)),
            ("Total", money(entry.total_amount)),
            ("Posted by", f"{entry.posted_by} on {when(entry.posted_at)}"),
            (
                "Reverses",
                link(
                    entry.reversal_of.entry_number,
                    reverse("accounting:journal_detail", args=[entry.reversal_of_id]),
                )
                if entry.reversal_of_id
                else "",
            ),
            (
                "Reversed by",
                link(reversed_by.entry_number, reverse("accounting:journal_detail", args=[reversed_by.pk]))
                if reversed_by
                else "",
            ),
        ]

    def document_sections(self):
        lines = list(self.object.lines.select_related("account", "customer", "supplier", "employee"))
        rows = [
            [
                str(line.account),
                str(line.party) if line.party else "",
                line.description,
                amount(line.debit),
                amount(line.credit),
            ]
            for line in lines
        ]
        total = self.object.total_amount
        return [
            Section(
                "Lines",
                ["Account", "Customer, supplier or employee", "Memo", "Debit", "Credit"],
                rows,
                footer=["Total", "", "", amount(total), amount(total)],
                numeric_from=3,
            )
        ]

    def document_actions(self):
        entry = self.object
        if (
            entry.kind == EntryKind.MANUAL
            and entry.reversal_of_id is None
            and not hasattr(entry, "reversed_by")
            and self.request.user.has_perm("accounting.reverse_journalentry")
        ):
            return [
                Action(
                    "Reverse",
                    reverse("accounting:journal_reverse", args=[entry.pk]),
                    style="outline",
                    needs_reason=True,
                )
            ]
        return []


class JournalReverseView(DocumentActionView):
    model = JournalEntry
    permission_required = "accounting.reverse_journalentry"
    errors = (AccountingError,)
    success_message = "Reversal {document.entry_number} posted."
    detail_url_name = "accounting:journal_detail"

    def perform(self, document, reason):
        return reverse_journal(
            document,
            reversal_date=timezone.localdate(),
            reason=reason,
            user=self.request.user,
            request=self.request,
        )


class ManualJournalCreateView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "accounting.add_journalentry"
    template_name = "documents/posting_form.html"

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "journals",
                "heading": "Post manual journal",
                "intro": "For entries no business document makes: capital, loans, bank charges, "
                "depreciation, and opening cash and bank balances.",
                "form_note": "A posted journal cannot be edited. A wrong journal is corrected by "
                "reversing it.",
                "back_url": reverse("accounting:journal_list"),
                "back_label": "Journal entries",
                "submit_label": "Post journal",
            },
            status=status,
        )

    def get(self, request):
        return self.render_form(ManualJournalForm())

    def post(self, request):
        form = ManualJournalForm(request.POST)
        if not form.is_valid():
            return self.render_form(form, status=400)
        data = form.cleaned_data
        lines = [
            debit(account, debit_amount, description=memo)
            if debit_amount
            else credit(account, credit_amount, description=memo)
            for account, debit_amount, credit_amount, memo in form.lines
        ]
        try:
            entry = post_manual_journal(
                entry_date=data["entry_date"],
                description=data["description"],
                lines=lines,
                user=request.user,
                submission_key=data["submission_key"],
                request=request,
            )
        except AccountingError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Journal {entry.entry_number} posted.")
        return HttpResponseRedirect(reverse("accounting:journal_detail", args=[entry.pk]))


# ---- Periods --------------------------------------------------------------------


class PeriodListView(RecordListView):
    model = AccountingPeriod
    url_namespace = "accounting"
    url_prefix = "period"
    nav_key = "periods"
    title = "Month closing"
    description = "Each calendar month opens by itself when the first entry of the month is saved."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Period", "name"),
        Column("From", "start_date"),
        Column("To", "end_date"),
        Column("Status", "get_status_display"),
        Column("Closed by", "closed_by"),
    )
    select_related = ("closed_by",)
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *PeriodStatus.choices),
            lookups={value: Q(status=value) for value in PeriodStatus.values},
        ),
    )


class PeriodDetailView(DocumentDetailView):
    model = AccountingPeriod
    nav_key = "periods"
    list_url_name = "accounting:period_list"
    list_label = "Month closing"

    def status(self):
        return (self.object.get_status_display(), "ok" if self.object.is_open else "muted")

    def document_fields(self):
        period = self.object
        return [
            ("From", date_text(period.start_date)),
            ("To", date_text(period.end_date)),
            ("Entries", str(period.entries.count())),
            ("Closed by", f"{period.closed_by} on {when(period.closed_at)}" if period.closed_by else ""),
            (
                "Last reopened",
                f"{period.reopened_by} on {when(period.reopened_at)}: {period.reopen_reason}"
                if period.reopened_by
                else "",
            ),
        ]

    def document_actions(self):
        period, user = self.object, self.request.user
        if period.is_open and user.has_perm("accounting.close_accountingperiod"):
            return [Action("Close period", reverse("accounting:period_close", args=[period.pk]))]
        if not period.is_open and user.has_perm("accounting.reopen_accountingperiod"):
            return [
                Action(
                    "Reopen period",
                    reverse("accounting:period_reopen", args=[period.pk]),
                    style="outline",
                    needs_reason=True,
                )
            ]
        return []


class PeriodCloseView(DocumentActionView):
    model = AccountingPeriod
    permission_required = "accounting.close_accountingperiod"
    errors = (AccountingError,)
    success_message = "Period {document.name} closed."
    detail_url_name = "accounting:period_detail"

    def perform(self, document, reason):
        return close_period(document, user=self.request.user, request=self.request)


class PeriodReopenView(DocumentActionView):
    model = AccountingPeriod
    permission_required = "accounting.reopen_accountingperiod"
    errors = (AccountingError,)
    success_message = "Period {document.name} reopened."
    detail_url_name = "accounting:period_detail"

    def perform(self, document, reason):
        return reopen_period(document, user=self.request.user, reason=reason, request=self.request)


# ---- Reports --------------------------------------------------------------------


def account_link(account: Account):
    return link(str(account), f"{reverse('accounting:ledger')}?account={account.pk}")


class TrialBalanceView(ReportView):
    nav_key = "trial_balance"
    title = "Trial balance"
    form_class = AsOfForm

    def report(self, form):
        as_of = form.as_of_date()
        rows, total_debit, total_credit = trial_balance(as_of)
        alerts = [] if total_debit == total_credit else ["Debits and credits do not agree. Check the ledger."]
        return {
            "intro": f"Balances as of {show_date(as_of)}.",
            "alerts": alerts,
            "sections": [
                Section(
                    "Accounts",
                    ["Account", "Type", "Debit", "Credit"],
                    [
                        [
                            account_link(row.account),
                            row.account.get_account_type_display(),
                            amount(row.debit),
                            amount(row.credit),
                        ]
                        for row in rows
                    ],
                    empty="Nothing has been posted yet.",
                    footer=["Total", "", amount(total_debit), amount(total_credit)],
                    numeric_from=2,
                )
            ],
        }


def group_section(group, *, total_label: str) -> Section:
    return Section(
        group.title,
        ["Account", "Amount"],
        [[account_link(row.account), amount(row.amount)] for row in group.rows],
        empty="None in this period.",
        footer=[total_label, money(group.total)],
        numeric_from=1,
    )


class ProfitLossView(ReportView):
    nav_key = "profit_loss"
    title = "Profit and loss"
    form_class = DateRangeForm

    def report(self, form):
        start, end = form.dates()
        statement = profit_and_loss(start, end)
        return {
            "intro": f"From {show_date(start)} to {show_date(end)}. Figures are the posted ledger entries, "
            "with stock at weighted-average cost.",
            "sections": [
                group_section(statement.revenue, total_label="Total revenue"),
                group_section(statement.cost_of_sales, total_label="Total cost of sales"),
                Section(
                    "Gross profit",
                    ["", "Amount"],
                    [],
                    empty="",
                    footer=["Gross profit", money(statement.gross_profit)],
                    numeric_from=1,
                ),
                group_section(statement.expenses, total_label="Total operating expenses"),
            ],
            "summary": [
                ("Net profit" if statement.net_profit >= 0 else "Net loss", money(abs(statement.net_profit)))
            ],
        }


class BalanceSheetView(ReportView):
    nav_key = "balance_sheet"
    title = "Balance sheet"
    form_class = AsOfForm

    def report(self, form):
        as_of = form.as_of_date()
        sheet = balance_sheet(as_of)
        equity = group_section(sheet.equity, total_label="Total equity")
        equity.rows.append(["Profit and loss to date", amount(sheet.profit_to_date)])
        equity.footer = ["Total equity", money(sheet.total_equity)]
        alerts = []
        if sheet.assets.total != sheet.total_liabilities_and_equity:
            alerts.append("Assets do not equal liabilities plus equity. Check the ledger.")
        return {
            "intro": f"As of {show_date(as_of)}. Profit to date is shown in equity until year-end closing "
            "is set up.",
            "alerts": alerts,
            "sections": [
                group_section(sheet.assets, total_label="Total assets"),
                group_section(sheet.liabilities, total_label="Total liabilities"),
                equity,
            ],
            "summary": [
                ("Total assets", money(sheet.assets.total)),
                ("Liabilities and equity", money(sheet.total_liabilities_and_equity)),
            ],
        }


class LedgerView(ReportView):
    nav_key = "trial_balance"
    title = "Account details"
    form_class = LedgerForm

    def report(self, form):
        start, end = form.dates()
        account = form.cleaned_data.get("account") if form.is_valid() else None
        if account is None:
            return {"intro": "Choose an account and a date range."}
        opening, rows, closing = account_ledger(account, start, end)
        if len(rows) > LEDGER_ROW_LIMIT:
            return {
                "intro": str(account),
                "alerts": ["Too many entries to show. Choose a shorter date range."],
            }
        table_rows = [["", "Opening balance", "", "", "", "", amount(opening) or "0.00"]]
        for row in rows:
            entry = row.line.entry
            table_rows.append(
                [
                    date_text(entry.entry_date),
                    link(entry.entry_number, reverse("accounting:journal_detail", args=[entry.pk])),
                    entry.description,
                    str(row.line.party) if row.line.party else "",
                    amount(row.line.debit),
                    amount(row.line.credit),
                    f"{row.running:,.2f}",
                ]
            )
        return {
            "intro": f"{account} from {show_date(start)} to {show_date(end)}. Balances are shown on the "
            f"account's normal ({'debit' if account.debit_normal else 'credit'}) side.",
            "sections": [
                Section(
                    "Entries",
                    ["Date", "Entry", "Description", "Party", "Debit", "Credit", "Balance"],
                    table_rows,
                    footer=["", "Closing balance", "", "", "", "", f"{closing:,.2f}"],
                    numeric_from=4,
                )
            ],
        }


class ReconciliationView(ReportView):
    nav_key = "reconciliation"
    title = "Ledger check"

    def report(self, form):
        checks = run_checks()
        failing = [check.name for check in checks if not check.ok]
        return {
            "intro": "Each control account compared with the records it summarises. Every difference must "
            "be zero before a period is closed.",
            "alerts": [f"Differences found: {', '.join(failing)}."] if failing else [],
            "summary": [] if failing else [("Result", "All accounts reconcile")],
            "sections": [
                Section(
                    "Checks",
                    ["Ledger account", "Compared with", "Ledger", "Records", "Difference"],
                    [
                        [
                            check.name,
                            check.source_label,
                            amount(check.ledger) or "0.00",
                            amount(check.source) or "0.00",
                            f"{check.difference:,.2f}",
                        ]
                        for check in checks
                    ],
                    numeric_from=2,
                )
            ],
        }
