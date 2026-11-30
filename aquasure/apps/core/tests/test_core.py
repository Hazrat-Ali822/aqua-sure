from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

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
