from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

from apps.audit.models import AuditEvent
from apps.audit.services import record_event


class LoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("accounts:password_change_done")

    def form_valid(self, form):
        response = super().form_valid(form)
        record_event(AuditEvent.Action.PASSWORD_CHANGED, actor=self.request.user, request=self.request)
        return response
