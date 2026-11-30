from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import ListView

from .models import AuditEvent


class AuditEventListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Read-only audit trail. Anonymous users are sent to sign in; others need the view permission."""

    permission_required = "audit.view_auditevent"
    template_name = "audit/event_list.html"
    context_object_name = "events"
    paginate_by = 50

    def selected_action(self) -> str:
        action = self.request.GET.get("action", "")
        return action if action in AuditEvent.Action.values else ""

    def get_queryset(self):
        queryset = AuditEvent.objects.only(
            "occurred_at", "action", "actor_username", "object_type", "object_repr", "ip_address"
        )
        action = self.selected_action()
        return queryset.filter(action=action) if action else queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["actions"] = AuditEvent.Action.choices
        context["selected_action"] = self.selected_action()
        return context
