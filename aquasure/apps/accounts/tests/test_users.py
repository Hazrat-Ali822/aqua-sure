"""The Users screen (Setup > Users): who may open it, what it saves, and what it refuses."""

from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.core.menu import build_menu
from apps.core.tests.helpers import PASSWORD, make_user, sync_roles
from apps.employees.models import Employee
from apps.offline.rules import ONLINE_ONLY, entry_mode, form_pages

NEW_PASSWORD = "Brook-Silver-Lamp-42"
USER_URLS = ("accounts:user_create", "accounts:user_update", "accounts:user_password")


def can_sign_in(username, password) -> bool:
    """Sign in through the real sign-in page (it goes through django-axes, which needs the request)."""
    client = Client()
    response = client.post(reverse("accounts:login"), {"username": username, "password": password})
    return response.status_code == 302 and "_auth_user_id" in client.session


def role_id(name):
    return Group.objects.get(name=name).pk


def new_user_data(**changes):
    data = {
        "username": "bilal",
        "first_name": "Bilal",
        "last_name": "Ahmed",
        "email": "",
        "roles": [role_id(roles.SALESMAN)],
        "password1": NEW_PASSWORD,
        "password2": NEW_PASSWORD,
    }
    data.update(changes)
    return data


class UsersTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.owner = make_user("owner", roles.OWNER_ADMIN)
        cls.salesman = make_user("salesman", roles.SALESMAN)
        cls.root = User.objects.create_superuser("root", password=PASSWORD)

    def setUp(self):
        self.client.force_login(self.owner)

    def edit_data(self, user, **changes):
        data = {
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "roles": [group.pk for group in user.groups.all()],
        }
        if user.is_active:
            data["is_active"] = "on"
        data.update(changes)
        return data


class WhoMayOpenTheScreenTests(UsersTestCase):
    def test_signed_out_visitors_are_sent_to_sign_in(self):
        self.client.logout()
        for name in ("accounts:user_list", "accounts:user_create"):
            with self.subTest(name=name):
                url = reverse(name)
                self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_only_the_owner_has_the_permissions(self):
        for role in roles.ROLE_PERMISSIONS:
            with self.subTest(role=role):
                person = make_user(f"person-{len(role)}-{role[:3]}", role)
                held = {
                    name
                    for name in ("view_user", "add_user", "change_user")
                    if person.has_perm(f"accounts.{name}")
                }
                self.assertEqual(
                    held, {"view_user", "add_user", "change_user"} if role == roles.OWNER_ADMIN else set()
                )

    def test_everyone_else_is_refused_on_every_page_of_it(self):
        self.client.force_login(self.salesman)
        for url in (
            reverse("accounts:user_list"),
            reverse("accounts:user_create"),
            reverse("accounts:user_update", args=[self.owner.pk]),
            reverse("accounts:user_password", args=[self.owner.pk]),
        ):
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 403)

    def test_the_owner_finds_it_under_setup_and_nobody_else_does(self):
        self.assertIn(reverse("accounts:user_list"), build_menu(self.owner)["pages"])
        self.assertNotIn(reverse("accounts:user_list"), build_menu(self.salesman)["pages"])


class UserListTests(UsersTestCase):
    def test_lists_each_person_with_their_roles_employee_and_sign_in(self):
        Employee.objects.create(employee_code="EMP-01", full_name="Salman Khan", user=self.salesman)
        response = self.client.get(reverse("accounts:user_list"))
        self.assertContains(response, "<h1>Users</h1>", html=True)
        self.assertContains(response, "salesman")
        self.assertContains(response, "Salman Khan")
        self.assertContains(response, roles.OWNER_ADMIN)
        self.assertContains(response, "Full access (setup account)")
        self.assertContains(response, "Never")  # nobody has signed in yet

    def test_a_person_who_cannot_sign_in_is_listed_under_the_other_filter(self):
        off = make_user("gone", roles.DRIVER)
        off.is_active = False
        off.save()
        self.assertNotContains(self.client.get(reverse("accounts:user_list")), ">gone<")
        self.assertContains(self.client.get(reverse("accounts:user_list"), {"status": "inactive"}), ">gone<")

    def test_the_system_administrator_has_no_edit_link(self):
        response = self.client.get(reverse("accounts:user_list"))
        self.assertContains(response, reverse("accounts:user_update", args=[self.salesman.pk]))
        self.assertNotContains(response, reverse("accounts:user_update", args=[self.root.pk]))

    def test_a_long_list_costs_no_more_queries_than_a_short_one(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)
            return len(queries)

        count()  # warm caches
        short = count()
        for number in range(8):
            person = make_user(f"extra{number}", roles.SALESMAN, roles.DRIVER)
            Employee.objects.create(employee_code=f"E-{number}", full_name=f"Extra {number}", user=person)
        self.assertEqual(count(), short)


class AddUserTests(UsersTestCase):
    def test_adds_a_person_who_can_then_sign_in_with_the_password_given(self):
        response = self.client.post(reverse("accounts:user_create"), new_user_data(), follow=True)
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.assertContains(response, "User “bilal” added.")
        person = User.objects.get(username="bilal")
        self.assertEqual([group.name for group in person.groups.all()], [roles.SALESMAN])
        self.assertTrue(person.is_active)
        self.assertFalse(person.is_staff or person.is_superuser)
        self.assertTrue(can_sign_in("bilal", NEW_PASSWORD))

    def test_a_route_role_is_told_to_link_the_employee_record(self):
        response = self.client.post(reverse("accounts:user_create"), new_user_data(), follow=True)
        self.assertContains(response, "Sign-in account of their employee record")
        other = self.client.post(
            reverse("accounts:user_create"),
            new_user_data(username="clerk", roles=[role_id(roles.ACCOUNTANT)]),
            follow=True,
        )
        self.assertNotContains(other, "Sign-in account of their employee record")

    def test_the_activity_log_records_who_and_which_roles_but_never_the_password(self):
        self.client.post(reverse("accounts:user_create"), new_user_data())
        person = User.objects.get(username="bilal")
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_id=str(person.pk))
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.details, {"roles": [roles.SALESMAN], "extra access": ""})
        self.assertNotIn(NEW_PASSWORD, str(event.details) + event.object_repr)
        self.assertNotIn(person.password, str(event.details))

    def test_the_form_has_the_plain_fields_and_a_show_password_box(self):
        response = self.client.get(reverse("accounts:user_create"))
        for text in (
            "Username",
            "First name",
            "Last name",
            "Roles",
            "Type the password again",
            "data-show-password",
        ):
            self.assertContains(response, text)
        self.assertContains(response, 'type="checkbox" name="roles"', count=len(roles.ROLE_PERMISSIONS))
        self.assertContains(response, 'autocomplete="new-password"', count=2)
        self.assertContains(response, 'data-offline="online-only"')
        self.assertNotContains(response, "Can sign in")

    def test_never_stores_a_staff_or_superuser_flag(self):
        self.client.post(reverse("accounts:user_create"), new_user_data(is_staff="on", is_superuser="on"))
        person = User.objects.get(username="bilal")
        self.assertFalse(person.is_staff or person.is_superuser)

    def refused(self, **changes):
        response = self.client.post(reverse("accounts:user_create"), new_user_data(**changes))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username=changes.get("username", "bilal")).exists())
        return response

    def test_refuses_two_passwords_that_differ(self):
        self.assertContains(
            self.refused(password2="Brook-Silver-Lamp-43"),
            "The two passwords are not the same.",
            status_code=400,
        )

    def test_refuses_a_weak_password(self):
        self.assertContains(
            self.refused(password1="short1", password2="short1"), "too short", status_code=400
        )
        self.assertContains(
            self.refused(password1="password12345", password2="password12345"), "too common", status_code=400
        )

    def test_refuses_a_password_that_repeats_the_name(self):
        response = self.refused(username="bilalahmed", password1="bilalahmed", password2="bilalahmed")
        self.assertContains(response, "too similar", status_code=400)

    def test_refuses_a_username_that_differs_only_by_capitals(self):
        response = self.refused(username="Salesman")
        self.assertContains(response, "Another user already has this username.", status_code=400)

    def test_refuses_an_email_another_user_already_has(self):
        User.objects.filter(pk=make_user("taken").pk).update(email="same@example.com")
        response = self.client.post(reverse("accounts:user_create"), new_user_data(email="SAME@example.com"))
        self.assertContains(response, "Another user already has this email address.", status_code=400)

    def test_needs_at_least_one_role(self):
        self.assertContains(
            self.refused(roles=[]), "Choose at least one role, or give some access below.", status_code=400
        )

    def test_only_the_roles_in_the_list_can_be_given(self):
        stray = Group.objects.create(name="Stray group")
        self.refused(roles=[stray.pk])


class ChangeUserTests(UsersTestCase):
    def test_changes_the_name_and_roles_and_logs_before_and_after(self):
        response = self.client.post(
            reverse("accounts:user_update", args=[self.salesman.pk]),
            self.edit_data(
                self.salesman, first_name="Salman", roles=[role_id(roles.DRIVER), role_id(roles.SALESMAN)]
            ),
            follow=True,
        )
        self.assertContains(response, "User “salesman” updated.")
        self.salesman.refresh_from_db()
        self.assertEqual(self.salesman.first_name, "Salman")
        self.assertEqual(sorted(g.name for g in self.salesman.groups.all()), [roles.DRIVER, roles.SALESMAN])
        event = AuditEvent.objects.get(
            action=AuditEvent.Action.RECORD_UPDATED, object_id=str(self.salesman.pk)
        )
        self.assertEqual(
            event.details["changes"],
            {
                "first name": ["", "Salman"],
                "roles": [roles.SALESMAN, f"{roles.DRIVER}, {roles.SALESMAN}"],
            },
        )

    def test_the_top_bar_keeps_showing_the_person_who_is_signed_in(self):
        """The person being edited must not take the place of the signed-in person in the profile menu."""
        self.salesman.first_name, self.salesman.last_name = "Salman", "Khan"
        self.salesman.save()
        for name in ("accounts:user_update", "accounts:user_password"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=[self.salesman.pk]))
                self.assertContains(response, 'title="owner"')
                self.assertNotContains(response, 'title="salesman"')

    def test_the_edit_page_shows_the_current_roles_ticked(self):
        response = self.client.get(reverse("accounts:user_update", args=[self.salesman.pk]))
        self.assertContains(response, f'value="{role_id(roles.SALESMAN)}" id="id_roles_', count=1)
        ticked = [
            part
            for part in response.content.decode().split("<input")
            if "checked" in part and 'name="roles"' in part
        ]
        self.assertEqual(len(ticked), 1)
        self.assertIn(f'value="{role_id(roles.SALESMAN)}"', ticked[0])
        self.assertContains(response, "Can sign in")
        self.assertContains(response, reverse("accounts:user_password", args=[self.salesman.pk]))

    def test_a_group_that_is_not_one_of_the_roles_is_left_alone(self):
        extra = Group.objects.create(name="Added on the admin site")
        self.salesman.groups.add(extra)
        self.client.post(
            reverse("accounts:user_update", args=[self.salesman.pk]),
            self.edit_data(self.salesman, roles=[role_id(roles.DRIVER)]),
        )
        self.assertEqual(
            sorted(g.name for g in self.salesman.groups.all()),
            sorted(["Added on the admin site", roles.DRIVER]),
        )

    def test_turning_off_the_sign_in_ends_the_persons_session_and_keeps_the_record(self):
        session = Client()
        session.force_login(self.salesman)
        self.assertEqual(session.get(reverse("dashboard:home")).status_code, 200)
        data = self.edit_data(self.salesman)
        del data["is_active"]
        self.client.post(reverse("accounts:user_update", args=[self.salesman.pk]), data)
        self.salesman.refresh_from_db()
        self.assertFalse(self.salesman.is_active)
        self.assertEqual(session.get(reverse("dashboard:home")).status_code, 302)
        self.assertFalse(can_sign_in("salesman", PASSWORD))

    def test_an_owner_cannot_change_their_own_roles_or_sign_in(self):
        url = reverse("accounts:user_update", args=[self.owner.pk])
        response = self.client.get(url)
        self.assertContains(response, "This is your own account.")
        self.assertNotContains(response, reverse("accounts:user_password", args=[self.owner.pk]))
        data = self.edit_data(self.owner, first_name="Omar", roles=[role_id(roles.AUDITOR)])
        del data["is_active"]
        self.client.post(url, data)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.first_name, "Omar")  # the name may change
        self.assertTrue(self.owner.is_active)
        self.assertEqual([g.name for g in self.owner.groups.all()], [roles.OWNER_ADMIN])

    def test_the_system_administrator_account_is_not_changed_here(self):
        for name in ("accounts:user_update", "accounts:user_password"):
            with self.subTest(name=name):
                url = reverse(name, args=[self.root.pk])
                response = self.client.post(
                    url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
                )
                self.assertRedirects(response, reverse("accounts:user_list"))
                self.assertContains(self.client.get(url, follow=True), "cannot be changed here")
        self.root.refresh_from_db()
        self.assertTrue(self.root.check_password(PASSWORD))

    def test_a_missing_person_is_not_found(self):
        for name in ("accounts:user_update", "accounts:user_password"):
            self.assertEqual(self.client.get(reverse(name, args=[999999])).status_code, 404)


class SetPasswordTests(UsersTestCase):
    def test_sets_a_new_password_and_signs_the_person_out_everywhere(self):
        session = Client()
        session.force_login(self.salesman)
        response = self.client.post(
            reverse("accounts:user_password", args=[self.salesman.pk]),
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
            follow=True,
        )
        self.assertContains(response, "New password set for “salesman”.")
        self.assertTrue(can_sign_in("salesman", NEW_PASSWORD))
        self.assertFalse(can_sign_in("salesman", PASSWORD))
        self.assertEqual(session.get(reverse("dashboard:home")).status_code, 302)

    def test_the_activity_log_says_it_was_set_but_never_what_it_is(self):
        self.client.post(
            reverse("accounts:user_password", args=[self.salesman.pk]),
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        event = AuditEvent.objects.get(
            action=AuditEvent.Action.PASSWORD_CHANGED, object_id=str(self.salesman.pk)
        )
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.details, {"set_by_owner": True})

    def test_refuses_passwords_that_differ_or_are_weak(self):
        url = reverse("accounts:user_password", args=[self.salesman.pk])
        for first, second, message in (
            (NEW_PASSWORD, "Brook-Silver-Lamp-43", "match"),
            ("short1", "short1", "too short"),
        ):
            with self.subTest(first=first):
                response = self.client.post(url, {"new_password1": first, "new_password2": second})
                self.assertContains(response, message, status_code=400)
        self.salesman.refresh_from_db()
        self.assertTrue(self.salesman.check_password(PASSWORD))

    def test_an_owner_sets_their_own_password_from_the_profile_menu_instead(self):
        url = reverse("accounts:user_password", args=[self.owner.pk])
        self.assertRedirects(self.client.get(url), reverse("accounts:password_change"))
        self.client.post(url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)  # still signed in


class NothingIsKeptOnADeviceTests(UsersTestCase):
    """A typed password must never wait in the queue of entries kept on a device (docs/offline-design.md)."""

    def test_the_three_forms_are_online_only(self):
        for name in USER_URLS:
            with self.subTest(name=name):
                args = [] if name == "accounts:user_create" else [1]
                self.assertEqual(entry_mode(reverse(name, args=args)), ONLINE_ONLY)

    def test_the_new_user_form_is_not_saved_ahead_of_time(self):
        self.assertNotIn(reverse("accounts:user_create"), form_pages())

    def test_every_form_here_says_so_on_the_page(self):
        for url in (
            reverse("accounts:user_create"),
            reverse("accounts:user_update", args=[self.salesman.pk]),
            reverse("accounts:user_password", args=[self.salesman.pk]),
        ):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), 'data-offline="online-only"')
