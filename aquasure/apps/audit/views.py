import json
from datetime import datetime, time

from django import forms
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.utils import timezone
from django.views.generic import DetailView, ListView

from apps.core.periods import period_context
from apps.core.tables import Col, Report, Table, csv_response

from .models import AuditEvent

SEARCH_MAX_LENGTH = 100
EXPORT_LIMIT = 10000
DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class AuditFilterForm(forms.Form):
    """Review filters (SRS Sprint 6: audit review). Unknown values are ignored, never trusted."""

    action = forms.ChoiceField(choices=[("", "All actions"), *AuditEvent.Action.choices], required=False)
    user = forms.CharField(label="User", max_length=SEARCH_MAX_LENGTH, required=False)
    record = forms.ChoiceField(label="Record type", required=False)
    start = forms.DateField(label="From", widget=DATE_INPUT, required=False)
    end = forms.DateField(label="To", widget=DATE_INPUT, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        types = (
            AuditEvent.objects.exclude(object_type="")
            .order_by("object_type")
            .values_list("object_type", flat=True)
        )
        self.fields["record"].choices = [("", "All records"), *((value, value) for value in types.distinct())]

    def filter(self, queryset):
        if not self.is_valid():
            return queryset
        data = self.cleaned_data
        if data["action"]:
            queryset = queryset.filter(action=data["action"])
        if data["user"]:
            queryset = queryset.filter(actor_username__icontains=data["user"].strip())
        if data["record"]:
            queryset = queryset.filter(object_type=data["record"])
        zone = timezone.get_current_timezone()
        if data["start"]:
            queryset = queryset.filter(
                occurred_at__gte=datetime.combine(data["start"], time.min, tzinfo=zone)
            )
        if data["end"]:
            queryset = queryset.filter(occurred_at__lte=datetime.combine(data["end"], time.max, tzinfo=zone))
        return queryset


class AuditEventListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Read-only audit trail. Anonymous users are sent to sign in; others need the view permission."""

    permission_required = "audit.view_auditevent"
    template_name = "audit/event_list.html"
    context_object_name = "events"
    paginate_by = 50

    def filter_form(self) -> AuditFilterForm:
        if not hasattr(self, "_form"):
            self._form = AuditFilterForm(self.request.GET or None)
        return self._form

    def selected_action(self) -> str:
        form = self.filter_form()
        return form.cleaned_data.get("action", "") if form.is_bound and form.is_valid() else ""

    def get_queryset(self):
        queryset = AuditEvent.objects.only(
            "occurred_at", "action", "actor_username", "object_type", "object_repr", "ip_address"
        )
        return self.filter_form().filter(queryset)

    def get(self, request, *args, **kwargs):
        if request.GET.get("format") == "csv":
            return self.export()
        return super().get(request, *args, **kwargs)

    def export(self):
        events = self.filter_form().filter(AuditEvent.objects.all())[:EXPORT_LIMIT]
        rows = [
            [
                timezone.localtime(event.occurred_at).strftime("%Y-%m-%d %H:%M:%S"),
                event.get_action_display(),
                event.actor_username or "System",
                event.object_type,
                event.object_id,
                event.object_repr,
                event.ip_address or "",
                json.dumps(event.details, sort_keys=True, default=str),
            ]
            for event in events
        ]
        columns = ["Time", "Action", "User", "Record type", "Record id", "Record", "IP address", "Details"]
        return csv_response("audit-log", Report(tables=[Table("Audit log", [Col(c) for c in columns], rows)]))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        context["form"] = self.filter_form()
        context["selected_action"] = self.selected_action()
        context["filter_query"] = params.urlencode()
        params["format"] = "csv"
        context["csv_url"] = f"?{params.urlencode()}"
        context.update(period_context(self.request.GET))
        return context


class AuditEventDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """One event with its details, for example the before and after values of an edit."""

    permission_required = "audit.view_auditevent"
    model = AuditEvent
    template_name = "audit/event_detail.html"
    context_object_name = "event"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["details"] = [
            (
                key,
                value if isinstance(value, str) else json.dumps(value, indent=2, sort_keys=True, default=str),
            )
            for key, value in sorted(self.object.details.items())
        ]
        return context
