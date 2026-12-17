from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounting.services import month_bounds
from apps.core.formats import show_date
from apps.core.menu import has_work_pages
from apps.core.periods import PeriodForm, period_links
from apps.reports.profit import month_summary
from apps.reports.queries import total_receivable

from . import metrics

# Label, URL name and the permission needed to add the record.
# (label, url name, permission, icon)
QUICK_ACTIONS = (
    ("Receive stock", "purchases:purchase_list", "purchases.add_purchasereceipt", "inbox"),
    ("Plan bottles to make", "production:batch_create", "production.add_productionbatch", "drop"),
    ("New sale", "sales:invoice_create", "sales.add_salesinvoice", "tag"),
    ("Money received", "payments:payment_create", "payments.add_customerpayment", "check-circle"),
    ("New expense", "expenses:expense_create", "expenses.add_expense", "clipboard"),
    ("Salesman loads", "route_sales:load_list", "route_sales.view_salesmanload", "truck"),
)

PERIODS = (("Today", "today"), ("This month", "month"))


class DashboardView(LoginRequiredMixin, TemplateView):
    """Landing page after sign-in: what the business did, in plain words.

    A figure is computed and shown only when the user holds the permission that guards it.
    """

    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.localdate()
        ranges = metrics.period_ranges(today)

        can_see_receipts = user.has_perm("purchases.view_purchasereceipt")
        can_see_production = user.has_perm("reports.view_production_report")
        can_see_sales = user.has_perm("reports.view_sales_report")
        can_see_payments = user.has_perm("payments.view_customerpayment") and can_see_sales
        can_see_receivables = user.has_perm("reports.view_receivables_report")
        can_see_stock = user.has_perm("inventory.view_stockbalance")
        can_see_profit = user.has_perm("accounting.view_financial_reports")

        money_to_collect = total_receivable() if can_see_receivables else None
        # The same call and month as the Profit and production page, so the figures always agree.
        profit = month_summary(*month_bounds(today)) if can_see_profit else None
        # Today and This month, unless other dates were chosen. The profit card stays monthly.
        shown = [(label, *ranges[key]) for label, key in PERIODS]
        first, last = PeriodForm(self.request.GET).dates()
        chosen = None
        if first or last:
            chosen = tuple(sorted((first or today.replace(day=1), last or today)))
            shown = [(f"{show_date(chosen[0])} to {show_date(chosen[1])}", *chosen)]
        date_links = period_links(self.request.GET, chosen)
        periods = []
        for label, start, end in shown:
            period = {
                "label": label,
                "stock_received": None,
                "made": None,
                "used": None,
                "sales": None,
                "money_received": None,
            }
            if can_see_receipts:
                count, lines = metrics.stock_received(start, end)
                period["stock_received"] = {"count": count, "lines": lines}
            if can_see_production:
                period["made"] = metrics.bottles_made(start, end)
                period["used"] = metrics.material_used(start, end)
            if can_see_sales:
                amount, lines = metrics.sales(start, end)
                period["sales"] = {"amount": amount, "lines": lines}
            if can_see_payments:
                period["money_received"] = metrics.money_received(start, end)
            if any(value is not None for key_, value in period.items() if key_ != "label"):
                periods.append(period)

        quick_actions = [
            (label, url_name, icon) for label, url_name, perm, icon in QUICK_ACTIONS if user.has_perm(perm)
        ]
        stock = metrics.stock_in_godown() if can_see_stock else None
        attention = metrics.needs_attention(user, today)

        context.update(
            {
                "quick_actions": quick_actions,
                "periods": periods,
                "date_links": date_links,
                "custom": chosen is not None and not any(link["current"] for link in date_links),
                "period_form": PeriodForm(self.request.GET),
                "money_to_collect": money_to_collect,
                "profit": profit,
                "stock": stock,
                "attention": attention,
                # A person whose access is only some pages of the menu (no figures here) has work areas too.
                "has_anything": bool(
                    has_work_pages(user)
                    or quick_actions
                    or periods
                    or money_to_collect is not None
                    or profit is not None
                    or stock is not None
                    or attention
                ),
            }
        )
        return context
