from django.contrib.admin.sites import site as admin_site
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditEvent

PASSWORD = "correct-horse-battery-staple"


class UserModelTests(TestCase):
    def test_project_uses_custom_user_model(self):
        self.assertIs(get_user_model(), User)

    def test_email_is_unique_case_insensitively(self):
        User.objects.create_user("first", email="owner@example.com", password=PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("second", email="OWNER@example.com", password=PASSWORD)

    def test_blank_emails_do_not_collide(self):
        User.objects.create_user("first", password=PASSWORD)
        User.objects.create_user("second", password=PASSWORD)
        self.assertEqual(User.objects.filter(email="").count(), 2)

    def test_admin_cannot_delete_users(self):
        request = RequestFactory().get("/")
        request.user = User.objects.create_superuser("root", password=PASSWORD)
        self.assertFalse(admin_site._registry[User].has_delete_permission(request))


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("salesman1", password=PASSWORD)
        self.login_url = reverse("accounts:login")

    def post_login(self, password):
        return self.client.post(self.login_url, {"username": "salesman1", "password": password})

    def test_successful_login_redirects_to_dashboard_and_is_audited(self):
        response = self.post_login(PASSWORD)
        self.assertRedirects(response, reverse("dashboard:home"))
        event = AuditEvent.objects.get(action=AuditEvent.Action.LOGIN)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.ip_address, "127.0.0.1")

    def test_failed_login_is_audited_without_the_password(self):
        response = self.post_login("wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password")
        event = AuditEvent.objects.get(action=AuditEvent.Action.LOGIN_FAILED)
        self.assertEqual(event.actor_username, "salesman1")
        self.assertIsNone(event.actor)
        self.assertNotIn("wrong-password", str(event.details))

    def test_repeated_failures_lock_the_account_even_for_the_right_password(self):
        for _ in range(5):
            self.post_login("wrong-password")
        response = self.post_login(PASSWORD)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many sign-in attempts", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_is_per_username_and_ip_pair(self):
        for _ in range(5):
            self.post_login("wrong-password")
        response = self.client.post(
            self.login_url, {"username": "salesman1", "password": PASSWORD}, REMOTE_ADDR="10.1.1.1"
        )
        self.assertRedirects(response, reverse("dashboard:home"))

    def test_sign_in_offers_show_password_without_inline_script(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn("data-show-password hidden", html)
        self.assertIn('<label for="show-password">Show password</label>', html)
        self.assertNotIn("<script>", html)

    def test_logged_in_user_visiting_login_is_redirected(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(self.login_url), reverse("dashboard:home"))

    def test_login_ignores_external_next_url(self):
        response = self.client.post(
            self.login_url + "?next=https://evil.example.com/",
            {"username": "salesman1", "password": PASSWORD, "next": "https://evil.example.com/"},
        )
        self.assertRedirects(response, reverse("dashboard:home"))


class LogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("storekeeper", password=PASSWORD)
        self.client.force_login(self.user)

    def test_logout_requires_post(self):
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)

    def test_logout_ends_session_and_is_audited(self):
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.LOGOUT, actor=self.user).exists())


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("accountant", password=PASSWORD)
        self.client.force_login(self.user)

    def test_password_change_is_audited_and_keeps_session(self):
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": "a-new-long-passphrase-42",
                "new_password2": "a-new-long-passphrase-42",
            },
        )
        self.assertRedirects(response, reverse("accounts:password_change_done"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("a-new-long-passphrase-42"))
        self.assertTrue(
            AuditEvent.objects.filter(action=AuditEvent.Action.PASSWORD_CHANGED, actor=self.user).exists()
        )
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    def test_short_password_is_rejected(self):
        response = self.client.post(
            reverse("accounts:password_change"),
            {"old_password": PASSWORD, "new_password1": "short1", "new_password2": "short1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "too short")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_anonymous_user_is_sent_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:password_change"))
        self.assertRedirects(
            response, reverse("accounts:login") + "?next=" + reverse("accounts:password_change")
        )
