"""The Users screen: who can sign in, and which roles they hold.

Only the owner reaches these forms (``accounts.add_user`` and ``accounts.change_user``). They never touch
the staff or superuser flags. What a person may do comes from their roles, plus the extra access the owner
ticks for them area by area (see ``access.py``).
"""

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError

from apps.core.forms import AccessibleErrorsMixin

from . import access
from .models import User
from .roles import ACCESS_AREAS, ROLE_PERMISSIONS


def role_names(user) -> list[str]:
    """The names of a person's roles, for the list, the audit log and the edit form."""
    return sorted(group.name for group in user.groups.all())


class RoleField(forms.ModelMultipleChoiceField):
    """The roles on offer: the ones in apps/accounts/roles.py, tick any number of them."""

    widget = forms.CheckboxSelectMultiple

    def __init__(self, **kwargs):
        super().__init__(
            queryset=Group.objects.filter(name__in=list(ROLE_PERMISSIONS)).order_by("name"),
            label="Roles",
            help_text="A person can open every page that any of their roles allows. "
            "For one person, add more under Extra access below.",
            required=False,
            **kwargs,
        )


class UserFormMixin(AccessibleErrorsMixin):
    """What both forms share: the name fields, the roles, the extra access and a username that is never a
    near copy."""

    own_account = False

    def add_access_fields(self, levels: dict[str, str]):
        """One drop-down per area of the Extra access table (levels: area key -> the person's level now)."""
        for area in ACCESS_AREAS:
            self.fields[access.field_name(area)] = forms.ChoiceField(
                label=area.label,
                choices=access.choices(area),
                required=False,
                initial=levels.get(area.key, ""),
            )

    @property
    def main_fields(self):
        """The boxes shown the usual way; the Extra access table is drawn on its own."""
        return [field for field in self.visible_fields() if not field.name.startswith("access_")]

    @property
    def access_sections(self):
        sections: dict[str, list] = {}
        for area in ACCESS_AREAS:
            sections.setdefault(area.section, []).append(self[access.field_name(area)])
        return [{"label": label, "fields": fields} for label, fields in sections.items()]

    def chosen_levels(self) -> dict[str, str]:
        return {area.key: self.cleaned_data.get(access.field_name(area), "") for area in ACCESS_AREAS}

    def clean(self):
        cleaned = super().clean()
        # A person who could open nothing could sign in and see an empty page.
        nothing_chosen = not cleaned.get("roles") and not any(self.chosen_levels().values())
        if nothing_chosen and not self.own_account and "roles" not in self.errors:
            self.add_error("roles", "Choose at least one role, or give some access below.")
        return cleaned

    def clean_username(self):
        username = self.cleaned_data["username"]
        same = User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk)
        if same.exists():
            raise ValidationError("Another user already has this username.")
        return username


class UserCreateForm(UserFormMixin, forms.ModelForm):
    roles = RoleField()
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 10 characters, not a common word. Tell the person to change it after signing in.",
    )
    password2 = forms.CharField(
        label="Type the password again",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email"]
        labels = {"first_name": "First name", "last_name": "Last name"}
        help_texts = {"username": "Letters, numbers and . @ + - _ only. The person types this to sign in."}

    field_order = ["username", "first_name", "last_name", "email", "roles", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_access_fields({})

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("The two passwords are not the same.")
        return password2

    def _post_clean(self):
        super()._post_clean()
        # After the name is on the instance, so a password that repeats the name is refused too.
        password = self.cleaned_data.get("password2")
        if password:
            try:
                password_validation.validate_password(password, self.instance)
            except ValidationError as error:
                self.add_error("password2", error)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
            user.groups.set(self.cleaned_data["roles"])
            access.save_levels(user, self.chosen_levels())
        return user


class UserUpdateForm(UserFormMixin, forms.ModelForm):
    roles = RoleField()

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "is_active"]
        labels = {
            "first_name": "First name",
            "last_name": "Last name",
            "is_active": "Can sign in",
        }
        help_texts = {
            "username": "Letters, numbers and . @ + - _ only. The person types this to sign in.",
            "is_active": "Turn this off when the person leaves. Their records stay; they cannot sign in.",
        }

    field_order = ["username", "first_name", "last_name", "email", "roles", "is_active"]

    def __init__(self, *args, own_account=False, **kwargs):
        super().__init__(*args, **kwargs)
        own_roles = self.instance.groups.filter(name__in=list(ROLE_PERMISSIONS))
        self.fields["roles"].initial = list(own_roles.values_list("pk", flat=True))
        self.add_access_fields(access.levels_of(self.instance))
        self.own_account = own_account
        if own_account:
            # Taking your own roles, access or sign-in away would lock the owner out of this screen.
            for name in ("roles", "is_active", *(access.field_name(area) for area in ACCESS_AREAS)):
                self.fields[name].disabled = True

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            self.save_roles(user)
            if not self.own_account:
                access.save_levels(user, self.chosen_levels())
        return user

    def save_roles(self, user):
        # Roles outside the list (a group added on the Django admin site) are left as they are.
        kept = user.groups.exclude(name__in=list(ROLE_PERMISSIONS))
        user.groups.set([*kept, *self.cleaned_data["roles"]])


class OwnerSetPasswordForm(AccessibleErrorsMixin, SetPasswordForm):
    """The owner types a new password for somebody else (they cannot type their own here)."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].label = "New password"
        self.fields[
            "new_password1"
        ].help_text = (
            "At least 10 characters, not a common word. Tell the person to change it after signing in."
        )
        self.fields["new_password2"].label = "Type the new password again"
        self.fields["new_password2"].help_text = ""
