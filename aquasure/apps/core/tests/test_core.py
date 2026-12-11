from django.conf import settings
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from apps.core.context_processors import business
from apps.core.http import client_ip
from apps.core.ratelimit import hit_rate_limit


class ClientIpTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self, forwarded=None):
        extra = {"REMOTE_ADDR": "10.0.0.1"}
        if forwarded is not None:
            extra["HTTP_X_FORWARDED_FOR"] = forwarded
        return self.factory.get("/", **extra)

    @override_settings(NUM_PROXIES=0)
    def test_without_proxies_ignores_forwarded_header(self):
        self.assertEqual(client_ip(self.request("203.0.113.9")), "10.0.0.1")

    @override_settings(NUM_PROXIES=1)
    def test_one_proxy_uses_rightmost_forwarded_address(self):
        # The left entry is client-supplied and must not be trusted.
        self.assertEqual(client_ip(self.request("198.51.100.7, 203.0.113.9")), "203.0.113.9")

    @override_settings(NUM_PROXIES=2)
    def test_two_proxies_skip_the_inner_proxy(self):
        self.assertEqual(client_ip(self.request("203.0.113.9, 192.168.1.5")), "203.0.113.9")

    @override_settings(NUM_PROXIES=2)
    def test_short_forwarded_header_falls_back_to_remote_addr(self):
        self.assertEqual(client_ip(self.request("203.0.113.9")), "10.0.0.1")


class RateLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_allows_up_to_limit_then_blocks(self):
        results = [hit_rate_limit("test", "key", limit=3, window_seconds=60) for _ in range(4)]
        self.assertEqual(results, [False, False, False, True])

    def test_keys_are_independent(self):
        for _ in range(3):
            hit_rate_limit("test", "first", limit=3, window_seconds=60)
        self.assertFalse(hit_rate_limit("test", "second", limit=3, window_seconds=60))

    def test_zero_limit_blocks_first_attempt(self):
        self.assertTrue(hit_rate_limit("test", "key", limit=0, window_seconds=60))


class SecurityHeaderTests(TestCase):
    def test_public_pages_send_csp_and_hardening_headers(self):
        response = self.client.get("/")
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("camera=()", response.headers["Permissions-Policy"])

    def test_admin_is_excluded_from_csp_but_keeps_other_headers(self):
        response = self.client.get("/admin/login/")
        self.assertNotIn("Content-Security-Policy", response.headers)
        self.assertIn("Permissions-Policy", response.headers)


class ShowDateTests(TestCase):
    def test_dates_and_times_read_the_same_everywhere(self):
        from datetime import date, datetime
        from zoneinfo import ZoneInfo

        from apps.core.formats import show_date, show_datetime

        self.assertEqual(show_date(date(2026, 12, 8)), "8 Dec 2026")
        self.assertEqual(show_date(None), "")
        moment = datetime(2026, 12, 8, 9, 14, tzinfo=ZoneInfo("UTC"))
        # Karachi is five hours ahead of UTC.
        self.assertEqual(show_datetime(moment), "8 Dec 2026, 14:14")
        self.assertEqual(show_date(moment), "8 Dec 2026")


class AssetLinkTests(TestCase):
    @override_settings(DEBUG=True)
    def test_local_pages_link_styles_with_a_change_marker(self):
        html = self.client.get("/").content.decode()
        self.assertRegex(html, r'href="/static/css/website\.css\?v=\d+"')

    def test_server_pages_link_plain_static_urls(self):
        html = self.client.get("/").content.decode()
        self.assertIn('href="/static/css/website.css"', html)


class BusinessPhoneLinkTests(SimpleTestCase):
    def link_for(self, phone):
        details = {"phone": phone, "whatsapp": "", "email": "", "address": "", "hours": ""}
        with override_settings(BUSINESS=details):
            return business(RequestFactory().get("/"))["business_phone_url"]

    def test_spaces_and_dashes_are_dropped_so_the_phone_dials_the_number(self):
        self.assertEqual(self.link_for("0349 1804120"), "tel:03491804120")
        self.assertEqual(self.link_for("0349-180 4120"), "tel:03491804120")

    def test_international_plus_sign_is_kept(self):
        self.assertEqual(self.link_for("+92 349 1804120"), "tel:+923491804120")

    def test_no_phone_means_no_link(self):
        self.assertEqual(self.link_for(""), "")

    def test_owner_number_is_the_default(self):
        self.assertEqual(settings.BUSINESS["phone"], "0349 1804120")
