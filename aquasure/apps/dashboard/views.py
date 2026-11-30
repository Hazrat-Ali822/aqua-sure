from datetime import timedelta

from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

from apps.audit.models import AuditEvent
from apps.website.models import Enquiry


class DashboardView(LoginRequiredMixin, TemplateView):
    """Landing page after sign-in. Each tile appears only when the user holds its permission."""

    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        tiles = []
        if user.has_perm("website.view_enquiry"):
            tiles.append(
                {
                    "label": "New website enquiries",
                    "value": Enquiry.objects.filter(status=Enquiry.Status.NEW).count(),
                    "url_name": "website_staff:enquiry_list",
                }
            )
        if user.has_perm("audit.view_auditevent"):
            since = timezone.now() - timedelta(hours=24)
            tiles.append(
                {
                    "label": "Failed sign-ins, last 24 hours",
                    "value": AuditEvent.objects.filter(
                        action=AuditEvent.Action.LOGIN_FAILED, occurred_at__gte=since
                    ).count(),
                    "url_name": "audit:event_list",
                }
            )
        context["tiles"] = tiles
        context["roles"] = list(user.groups.values_list("name", flat=True))
        return context
