"""Setup > Users: add a person, give them roles, turn their sign-in off, set a password for them.

Nobody is deleted here (the model keeps users for the audit trail); a person who leaves is turned off.
What a person may do comes from their roles, which are the groups made by ``manage.py sync_roles``, plus
any extra access the owner gives them area by area (``access.py``).
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import CreateView, FormView, UpdateView

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.crud import CONFLICT_MESSAGE, Column, ListFilter, RecordListView
from apps.core.formats import show_datetime

from . import access, roles
from .forms import OwnerSetPasswordForm, UserCreateForm, UserUpdateForm, role_names
from .models import User

SETUP_ACCOUNT = "Full access (setup account)"
# People on these roles are found on route loads by their employee record, so they need one.
ROUTE_ROLES = {roles.SALESMAN, roles.DRIVER}


def roles_text(user) -> str:
    return SETUP_ACCOUNT if user.is_superuser else ", ".join(role_names(user)) or "None yet"


def employee_name(user) -> str:
    employee = getattr(user, "employee", None)
    return employee.full_name if employee is not None else ""


def last_sign_in(user) -> str:
    return show_datetime(user.last_login) if user.last_login else "Never"


def describe(user) -> dict[str, str]:
    """The readable values kept in the activity log before and after a change (never the password)."""
    return {
        "username": user.username,
        "first name": user.first_name,
        "last name": user.last_name,
        "email": user.email,
        "can sign in": "yes" if user.is_active else "no",
        "roles": ", ".join(role_names(user)),
        "extra access": access.access_text(user),
    }


class UserListView(RecordListView):
    model = User
    url_namespace = "accounts"
    url_prefix = "user"
    nav_key = "users"
    title = "Users"
    description = (
        "Everyone who can sign in to this app, and which pages their roles and extra access let them open."
    )
    add_label = "New user"
    columns = (
        Column("Username", "username"),
        Column("Name", "get_full_name"),
        Column("Roles", roles_text),
        Column("Extra access", access.access_text),
        Column("Employee", employee_name),
        Column("Can sign in", "is_active"),
        Column("Last signed in", last_sign_in),
    )
    search_fields = ("username", "first_name", "last_name", "email")
    select_related = ("employee",)
    filters = (
        ListFilter(
            name="status",
            label="Show",
            options=(("active", "Can sign in"), ("inactive", "Cannot sign in"), ("all", "All")),
            lookups={"active": Q(is_active=True), "inactive": Q(is_active=False)},
            default="active",
        ),
    )

    def base_queryset(self):
        return User.objects.prefetch_related("groups", "user_permissions__content_type")

    def row_link(self, obj, can_change):
        # The setup account (a superuser) is not changed from here.
        return ("", "") if obj.is_superuser else super().row_link(obj, can_change)


class UserPageMixin:
    """The look of the Users forms: they share the master-data form page."""

    template_name = "accounts/user_form.html"
    # Not "user": that name belongs to the signed-in person, and the page's top bar shows it.
    context_object_name = "account"
    heading = ""
    form_note = ""
    show_password_box = False

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            nav_key="users",
            verbose_name_plural="users",
            list_url=reverse("accounts:user_list"),
            heading=self.heading,
            form_note=self.form_note,
            show_password_box=self.show_password_box,
        )
        return context

    def form_invalid(self, form):
        return self.render_to_response(self.get_context_data(form=form), status=400)


class AccountPageMixin:
    """For pages about one person: load them, and turn away accounts that must not be changed from here.

    It sits after the permission mixins, so a visitor who may not be here is refused before any lookup.
    """

    def dispatch(self, request, *args, **kwargs):
        self.account = get_object_or_404(User, pk=kwargs["pk"])
        refusal = self.refusal()
        if refusal:
            message, url = refusal
            messages.error(request, message)
            return redirect(url)
        return super().dispatch(request, *args, **kwargs)

    def refusal(self) -> tuple[str, str] | None:
        if self.account.is_superuser:
            return (
                f"“{self.account}” is the setup account and cannot be changed here.",
                reverse("accounts:user_list"),
            )
        return None

    @property
    def own_account(self) -> bool:
        return self.account.pk == self.request.user.pk

    def get_object(self, queryset=None):
        return self.account


@method_decorator(sensitive_post_parameters("password1", "password2"), name="dispatch")
class UserCreateView(LoginRequiredMixin, PermissionRequiredMixin, UserPageMixin, CreateView):
    permission_required = "accounts.add_user"
    model = User
    form_class = UserCreateForm
    heading = "New user"
    show_password_box = True

    def form_valid(self, form):
        try:
            with transaction.atomic():
                self.object = form.save()
                record_event(
                    AuditEvent.Action.RECORD_CREATED,
                    actor=self.request.user,
                    request=self.request,
                    obj=self.object,
                    details={
                        "roles": role_names(self.object),
                        "extra access": access.access_text(self.object),
                    },
                )
        except IntegrityError:
            form.instance.pk = None
            form.add_error(None, CONFLICT_MESSAGE)
            return self.form_invalid(form)
        text = f"User “{self.object}” added."
        if ROUTE_ROLES & set(role_names(self.object)):
            text += (
                " To use them on routes, choose this user as the Sign-in account of their employee record."
            )
        messages.success(self.request, text)
        return redirect("accounts:user_list")


class UserUpdateView(
    LoginRequiredMixin, PermissionRequiredMixin, AccountPageMixin, UserPageMixin, UpdateView
):
    permission_required = "accounts.change_user"
    model = User
    form_class = UserUpdateForm

    @property
    def heading(self):
        return f"Edit user: {self.account}"

    @property
    def form_note(self):
        if self.own_account:
            return (
                "This is your own account. You cannot change your roles or turn off your sign-in here. "
                "Change your password from Change password in your profile menu."
            )
        return ""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["own_account"] = self.own_account
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Taken before the form changes anything on the person.
        self.before = describe(self.account)
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if not self.own_account:
            context["password_url"] = reverse("accounts:user_password", args=[self.account.pk])
        return context

    def form_valid(self, form):
        try:
            with transaction.atomic():
                self.object = form.save()
                after = describe(self.object)
                changes = {
                    name: [self.before[name], value]
                    for name, value in after.items()
                    if self.before[name] != value
                }
                record_event(
                    AuditEvent.Action.RECORD_UPDATED,
                    actor=self.request.user,
                    request=self.request,
                    obj=self.object,
                    details={"changes": changes},
                )
        except IntegrityError:
            form.add_error(None, CONFLICT_MESSAGE)
            return self.form_invalid(form)
        messages.success(self.request, f"User “{self.object}” updated.")
        return redirect("accounts:user_list")


@method_decorator(sensitive_post_parameters("new_password1", "new_password2"), name="dispatch")
class UserPasswordView(
    LoginRequiredMixin, PermissionRequiredMixin, AccountPageMixin, UserPageMixin, FormView
):
    permission_required = "accounts.change_user"
    form_class = OwnerSetPasswordForm
    show_password_box = True

    def refusal(self):
        if self.own_account:
            # Setting your own password here would sign you out; the profile menu keeps you signed in.
            return "Change your own password with Change password in your profile menu.", reverse(
                "accounts:password_change"
            )
        return super().refusal()

    @property
    def heading(self):
        return f"Set a new password for {self.account}"

    @property
    def form_note(self):
        return "They are signed out of every device and must sign in with the new password."

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.account
        return kwargs

    def form_valid(self, form):
        with transaction.atomic():
            form.save()
            # The password itself is never written down, only that it was set and by whom.
            record_event(
                AuditEvent.Action.PASSWORD_CHANGED,
                actor=self.request.user,
                request=self.request,
                obj=self.account,
                details={"set_by_owner": True},
            )
        messages.success(self.request, f"New password set for “{self.account}”.")
        return redirect("accounts:user_list")
