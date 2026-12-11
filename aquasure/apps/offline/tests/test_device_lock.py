"""The device lock and the wipe after days without the server (docs/offline-design.md, phase 4).

The PIN screen itself runs in the browser (static/js/lock.js) and was checked there; these tests keep the
pieces that must agree with each other from drifting apart: the settings, the tags, the worker, the scripts.
"""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import roles
from apps.core.tests.helpers import make_user, sync_roles
from apps.offline.views import SERVICE_WORKER_FILE, WIPE_DAYS_PLACEHOLDER

STATIC = Path(settings.BASE_DIR) / "static"
LOCK_JS = STATIC / "js" / "lock.js"
PAGE_JS = STATIC / "js" / "pwa.js"
APP_CSS = STATIC / "css" / "app.css"


def lock_tag(html: str) -> str:
    match = re.search(r"<script[^>]*js/lock\.js[^>]*>", html)
    assert match, "the page has no lock script"
    return match.group(0)


class LockScriptTagTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.user = make_user("owner", roles.OWNER_ADMIN)

    def setUp(self):
        self.client.force_login(self.user)
        self.html = self.client.get(reverse("dashboard:home")).content.decode()
        self.tag = lock_tag(self.html)

    def test_it_is_loaded_in_the_head_and_is_not_deferred(self):
        """Deferred, it would run after the page was painted, and a locked page would show for a moment."""
        self.assertNotIn("defer", self.tag)
        self.assertNotIn("async", self.tag)
        self.assertLess(self.html.index("js/lock.js"), self.html.index("</head>"))
        self.assertLess(self.html.index("js/lock.js"), self.html.index("js/pwa.js"))

    def test_it_knows_who_is_signed_in_and_the_settings(self):
        self.assertIn(f'data-user-id="{self.user.pk}"', self.tag)
        self.assertIn('data-idle-minutes="5"', self.tag)
        self.assertIn('data-pin-required=""', self.tag)
        self.assertIn('data-login-path="/app/login/"', self.tag)
        self.assertIn('data-logout-path="/app/logout/"', self.tag)

    @override_settings(OFFLINE_IDLE_LOCK_MINUTES=12, OFFLINE_PIN_REQUIRED=True)
    def test_the_settings_reach_the_script(self):
        tag = lock_tag(self.client.get(reverse("dashboard:home")).content.decode())
        self.assertIn('data-idle-minutes="12"', tag)
        self.assertIn('data-pin-required="1"', tag)

    def test_the_menu_has_the_line_and_buttons(self):
        for marker in ("data-device-lock", "data-device-lock-set", "data-device-lock-now"):
            self.assertIn(marker, self.html)

    def test_the_sign_in_page_and_a_signed_out_fallback_page_name_nobody(self):
        """With no user id the script does nothing, so nobody is asked for a PIN they never made."""
        self.client.logout()
        for name in ("accounts:login", "offline:page"):
            with self.subTest(name=name):
                tag = lock_tag(self.client.get(reverse(name)).content.decode())
                self.assertIn('data-user-id=""', tag)

    def test_the_script_is_a_static_file(self):
        self.assertTrue(finders.find("js/lock.js"))


class LockScriptAgreementTests(TestCase):
    """What the scripts, the page and the style sheet must say the same way."""

    def setUp(self):
        self.lock = LOCK_JS.read_text(encoding="utf-8")
        self.page = PAGE_JS.read_text(encoding="utf-8")
        self.css = APP_CSS.read_text(encoding="utf-8")

    def test_the_page_script_hears_the_lock_script_give_up(self):
        event = "aquasure:wipe"
        self.assertIn(f'new Event("{event}")', self.lock)
        self.assertIn(f'addEventListener("{event}"', self.page)

    def test_the_class_that_hides_the_page_is_the_one_the_style_sheet_knows(self):
        self.assertIn('classList.add("is-locked")', self.lock)
        hide = r"html\.is-locked body > :not\(\.lock-screen\)\s*\{\s*visibility:\s*hidden"
        self.assertRegex(self.css, hide)
        self.assertIn('class: "lock-screen"', self.lock)

    def test_the_lock_is_judged_when_a_page_comes_back_and_not_by_counting_timers(self):
        for needed in ("visibilitychange", "pageshow", '"storage"', "Date.now() - last > idleMs"):
            with self.subTest(needed=needed):
                self.assertIn(needed, self.lock)

    def test_the_pin_is_kept_as_a_salted_hash_only(self):
        self.assertIn("PBKDF2", self.lock)
        self.assertIn("getRandomValues", self.lock)
        # What is written under the PIN's key is the record built from the hash, never the typed digits.
        record = "JSON.stringify({ salt: toHex(salt), hash: await digest(pin, salt) })"
        self.assertIn(f"write(PIN_KEY, {record})", self.lock)

    def test_the_lock_script_does_not_read_a_form_by_its_properties(self):
        """A field called "method" or "action" hides the form's own property (see test_offline)."""
        properties = r"\bform\.(method|action|reset|submit|requestSubmit|target|name|id)\b(?!\s*=)"
        self.assertIsNone(re.search(properties, self.lock))

    def test_the_lock_is_cleared_on_the_sign_in_page_only(self):
        """Offline, signing out cannot reach the server; the lock must stay until a real sign-in."""
        start = self.lock.index("window.location.pathname === loginPath")
        self.assertIn("clearAll()", self.lock[start : start + 200])
        self.assertEqual(self.page.count("aquasure.pin"), 0)


class WipeAfterDaysTests(TestCase):
    def setUp(self):
        self.source = SERVICE_WORKER_FILE.read_text(encoding="utf-8").replace("\r\n", "\n")

    def served(self):
        return self.client.get(reverse("offline:service_worker")).content.decode()

    def test_the_worker_file_has_a_place_for_the_number_of_days(self):
        self.assertEqual(self.source.count(WIPE_DAYS_PLACEHOLDER), 1)

    def test_the_default_is_a_week(self):
        self.assertIn('Number("7")', self.served())
        self.assertNotIn(WIPE_DAYS_PLACEHOLDER, self.served())

    @override_settings(OFFLINE_WIPE_AFTER_DAYS=30)
    def test_the_setting_is_put_in_the_worker(self):
        self.assertIn('Number("30")', self.served())

    @override_settings(OFFLINE_WIPE_AFTER_DAYS=0)
    def test_zero_means_the_wipe_is_off(self):
        self.assertIn('Number("0")', self.served())
        # The worker treats a zero, and anything that is not a number, as "never".
        self.assertIn("!(WIPE_AFTER_DAYS > 0)", self.source)

    def test_a_saved_copy_is_shown_only_through_the_check(self):
        """If a copy could be shown without it, an old one would be painted before it was deleted."""
        self.assertIn("return saved ? servedCopy(saved) : offlineFallback();", self.source)
        self.assertEqual(self.source.count("return withBanner("), 1)  # only servedCopy shows a saved copy
        self.assertIn(
            "await clearPages();\n    await noteWipe();\n    return expiredPage();\n  }\n"
            "  return withBanner(saved);",
            self.source,
        )

    def test_the_time_is_kept_where_the_wipe_cannot_delete_it(self):
        """The wipe deletes the page cache; the time must survive it, or the next copy is never dated."""
        self.assertRegex(self.source, r"caches\.open\(STATIC_CACHE\);\s*await cache\.put\(CONTACT_URL")
        self.assertRegex(self.source, r"function clearPages\(\) \{\s*return caches\.delete\(PAGE_CACHE\);")

    def test_the_page_script_learns_that_the_pages_were_wiped(self):
        """Without this it would believe it still has the pages and not save them again after sign-in."""
        page_js = PAGE_JS.read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertRegex(self.source, r"WIPED_URL = \"/app/offline/wiped-at/\"")
        self.assertRegex(
            self.source,
            r"async function noteWipe\(\) \{\s*try \{\s*const cache = await caches\.open\(STATIC_CACHE\)",
        )
        self.assertIn("/app/offline/wiped-at/", page_js)  # the same address on both sides
        self.assertIn("async function wipedSinceSaved()", page_js)
        # The check comes before the "am I behind?" decision, so one refresh pass saves everything again.
        self.assertLess(
            page_js.index("if (await wipedSinceSaved())"), page_js.index("const behind = isBehind();")
        )

    def test_a_missing_or_future_time_counts_from_now_and_does_not_wipe(self):
        self.assertIn("last > now", self.source)
        self.assertIn("!(last > 0)", self.source)

    def test_pages_the_worker_does_not_load_tell_it_the_server_answered(self):
        self.assertIn('data.type === "contact"', self.source)
        self.assertIn('postMessage({ type: "contact" })', PAGE_JS.read_text(encoding="utf-8"))
        # An answer from the server's front door (502, 503, 504) is not the application answering.
        self.assertIn("response.status < 500", self.source)

    def test_the_expired_answer_is_not_mistaken_for_a_fresh_page_by_a_refresh(self):
        """The refresh counts a 200 with no saved-copy header as fresh; the expired page must be a 503."""
        self.assertRegex(self.source, r"function expiredPage\(\)[\s\S]*?503\s*\);")
