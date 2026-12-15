"""Security sweep over every ERP URL (Sprint 6 security testing, SRS FR-003).

The URL list is read from the URL configuration, so a new screen is covered automatically:
- signed-out visitors are sent to sign in, whatever the method, and learn nothing about records
- a signed-in user without a role is refused (403) everywhere except their own account pages
- a superuser can open every page without a server error
"""

from django.test import TestCase
from django.urls import NoReverseMatch, URLPattern, URLResolver, get_resolver, reverse

from apps.accounts.models import User

MISSING_ID = 999999
# Pages any signed-in user may open: their dashboard and their own password.
OPEN_TO_ANY_USER = {
    "dashboard:home",
    "accounts:password_change",
    "accounts:password_change_done",
    "offline:waiting",  # the signed-in person's own list of entries kept on the device
}
ACCOUNT_FLOW = {"accounts:login", "accounts:logout"}
# What a browser fetches to install the ERP and keep it working offline. They are public on purpose
# (the browser asks without a session) and hold no business data; see docs/offline-design.md. The
# session answer is empty unless someone is signed in, and then it is about that person only.
PUBLIC_APP_FILES = {
    "offline:manifest",
    "offline:service_worker",
    "offline:outbox_script",
    "offline:session",
    "offline:page",
}


def erp_urls() -> list[tuple[str, str, bool]]:
    """(url name, path, needs an id) for every named URL under /app/."""
    found = []

    def walk(patterns, namespace=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns, pattern.namespace or namespace)
            elif isinstance(pattern, URLPattern) and pattern.name and namespace:
                name = f"{namespace}:{pattern.name}"
                kwargs = {key: MISSING_ID for key in pattern.pattern.converters}
                try:
                    path = reverse(name, kwargs=kwargs)
                except NoReverseMatch:  # names that need other arguments are not ERP pages
                    continue
                if path.startswith("/app/"):
                    found.append((name, path, bool(kwargs)))

    walk(get_resolver().url_patterns)
    return sorted(set(found))


class SecuritySweepTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.urls = erp_urls()
        cls.no_role = User.objects.create_user("no-role", password="a-long-test-password-1")
        cls.admin = User.objects.create_superuser("admin", password="a-long-test-password-1")

    def test_the_sweep_finds_the_erp(self):
        names = {name for name, _, _ in self.urls}
        for expected in (
            "accounting:journal_list",
            "payroll:payroll_pay",
            "reports:sales",
            "sales:invoice_detail",
        ):
            self.assertIn(expected, names)
        self.assertGreater(len(self.urls), 150)

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        login = reverse("accounts:login")
        for name, path, _ in self.urls:
            if name in ACCOUNT_FLOW | PUBLIC_APP_FILES:
                continue
            for method in ("get", "post"):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(path)
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response["Location"].startswith(login))

    def test_install_files_are_the_only_public_pages_and_can_only_be_read(self):
        names = {name for name, _, _ in self.urls}
        self.assertLessEqual(PUBLIC_APP_FILES, names)
        for name, path, _ in self.urls:
            if name in PUBLIC_APP_FILES:
                with self.subTest(name=name):
                    self.assertEqual(self.client.get(path).status_code, 200)
                    self.assertEqual(self.client.post(path).status_code, 405)

    def test_users_without_a_role_are_refused(self):
        self.client.force_login(self.no_role)
        for name, path, _ in self.urls:
            if name in OPEN_TO_ANY_USER | ACCOUNT_FLOW | PUBLIC_APP_FILES:
                continue
            with self.subTest(name=name):
                self.assertEqual(self.client.get(path).status_code, 403)
                self.assertEqual(self.client.post(path).status_code, 403)

    def test_every_page_opens_for_a_superuser_without_errors(self):
        self.client.force_login(self.admin)
        for name, path, needs_id in self.urls:
            if name in ACCOUNT_FLOW:
                continue
            with self.subTest(name=name):
                status = self.client.get(path).status_code
                # A missing record is 404; POST-only actions refuse GET with 405.
                allowed = {404, 405} if needs_id else {200, 302, 405}
                self.assertIn(status, allowed)

    def test_stock_list_opens_for_a_superuser_when_stock_exists(self):
        """Regression: a superuser holds every permission, and the stock list offered an Edit link
        to a page that does not exist, which crashed the page once any stock was held."""
        from decimal import Decimal

        from apps.core.tests import factories
        from apps.inventory.services import StockLine, post_movement

        post_movement(
            movement_type="adjustment",
            warehouse=factories.warehouse(),
            lines=[StockLine(factories.variant(), qty_in=Decimal("5"), unit_cost=Decimal("10"))],
            user=self.admin,
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("inventory:bottle_stock_list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, ">Edit<")
