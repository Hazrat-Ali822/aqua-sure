"""The owner's monthly "Profit and production" page (read-only)."""

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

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
        start, end = month_range(self.request.GET.get("month"), today)
        summary = month_summary(start, end)
        can_see_batches = self.request.user.has_perm("reports.view_production_report")
        can_see_products = self.request.user.has_perm("reports.view_sales_report")
        is_this_month = start == today.replace(day=1)
        context.update(
            {
                "nav_key": "profit_production",
                "months": month_choices(today),
                "selected_month": f"{start:%Y-%m}",
                "start": start,
                "end": end,
                "summary": summary,
                "batches": batch_rows(start, end) if can_see_batches else None,
                "products": product_sales(start, end, summary) if can_see_products else None,
                # "this month" for the current month, otherwise the month's name.
                "month_label": "this month" if is_this_month else f"{start:%B %Y}",
                "in_month": "this month" if is_this_month else f"in {start:%B %Y}",
            }
        )
        return context
