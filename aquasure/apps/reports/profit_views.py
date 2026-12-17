"""The owner's monthly "Profit and production" page (read-only)."""

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.formats import show_date
from apps.core.periods import PeriodForm, period_links

from .profit import batch_rows, month_choices, month_range, month_summary, product_sales


class ProfitProductionView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    # The same permission as the accountant's Profit and loss report; batch rows also need the
    # production report permission and bottles sold needs the sales report permission.
    permission_required = "accounting.view_financial_reports"
    template_name = "reports/profit_production.html"
    http_method_names = ["get"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        month_start, month_end = month_range(self.request.GET.get("month"), today)
        range_form = PeriodForm(self.request.GET)
        first, last = range_form.dates()
        # From and To win over the month list; a side left empty keeps the month's own day.
        chosen = bool(first or last)
        start, end = first or month_start, last or month_end
        if start > end:
            start, end = end, start
        summary = month_summary(start, end)
        can_see_batches = self.request.user.has_perm("reports.view_production_report")
        can_see_products = self.request.user.has_perm("reports.view_sales_report")
        # Days after today hold nothing yet, so the 1st to today counts as the whole of this month.
        shown = (start, min(end, today))
        month_first, month_last = month_range(f"{start:%Y-%m}", today)
        whole_month = shown == (month_first, min(month_last, today))
        is_this_month = whole_month and start == today.replace(day=1)
        between = f"from {show_date(start)} to {show_date(end)}"
        periods = period_links(self.request.GET, shown)
        if is_this_month:
            month_label, in_month = "this month", "this month"
        elif whole_month:
            month_label, in_month = f"{start:%B %Y}", f"in {start:%B %Y}"
        else:
            month_label, in_month = "these dates", between
        context.update(
            {
                "nav_key": "profit_production",
                "months": month_choices(today),
                "selected_month": f"{month_start:%Y-%m}" if not chosen else "",
                "whole_month": whole_month,
                "periods": periods,
                "custom": chosen and not any(link["current"] for link in periods),
                "range_form": PeriodForm(initial={"start": start, "end": end}),
                "start": start,
                "end": end,
                "summary": summary,
                "batches": batch_rows(start, end) if can_see_batches else None,
                "products": product_sales(start, end, summary) if can_see_products else None,
                "month_label": month_label,
                "in_month": in_month,
            }
        )
        return context
