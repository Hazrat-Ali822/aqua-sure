import re
import struct
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from apps.accounts.roles import OWNER_ADMIN
from apps.core.tests.helpers import make_user, sync_roles
from apps.offline.views import OUTBOX_SCRIPT_FILE, SERVICE_WORKER_FILE

STATIC_JS = Path(settings.BASE_DIR) / "static" / "js" / "pwa.js"
OUTBOX_JS = Path(OUTBOX_SCRIPT_FILE)


def png_size(path):
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def js_constant(source, name):
    """The string value of ``const NAME = "..."`` or ``const NAME = '...'`` in a script."""
    match = re.search(r"const\s+" + name + r"\s*=\s*([\"'])(.*?)\1", source)
    assert match, f"{name} not found"
    return match.group(2)


class ManifestTests(TestCase):
    def setUp(self):
        self.response = self.client.get(reverse("offline:manifest"))
        self.data = self.response.json()

    def test_manifest_is_public_and_has_the_manifest_type(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(self.response["Content-Type"], "application/manifest+json")

    def test_app_starts_on_home_and_stays_inside_the_erp(self):
        self.assertEqual(self.data["start_url"], reverse("dashboard:home"))
        self.assertEqual(self.data["scope"], "/app/")
        self.assertTrue(self.data["start_url"].startswith(self.data["scope"]))
        self.assertEqual(self.data["display"], "standalone")
        self.assertEqual(self.data["name"], "AQUA SURE")

    def test_theme_colour_is_the_site_blue(self):
        self.assertEqual(self.data["theme_color"], "#063B5C")

    def test_every_icon_exists_and_has_the_size_it_claims(self):
        purposes = set()
        for icon in self.data["icons"]:
            with self.subTest(icon=icon["src"]):
                relative = icon["src"].removeprefix(settings.STATIC_URL.lstrip("/").join(["/", ""]))
                found = finders.find(relative)
                self.assertIsNotNone(found, icon["src"])
                width, height = (int(n) for n in icon["sizes"].split("x"))
                self.assertEqual(png_size(found), (width, height))
                purposes.add(icon["purpose"])
        # Chrome needs a 192 and a 512 icon to offer "Install"; Android crops the maskable one.
        self.assertEqual(purposes, {"any", "maskable"})
        self.assertEqual(
            sorted(icon["sizes"] for icon in self.data["icons"] if icon["purpose"] == "any"),
            ["192x192", "512x512"],
        )

    def test_iphone_home_screen_icon_exists(self):
        found = finders.find("img/apple-touch-icon.png")
        self.assertIsNotNone(found)
        self.assertEqual(png_size(found), (180, 180))


class ServiceWorkerTests(TestCase):
    def setUp(self):
        self.source = SERVICE_WORKER_FILE.read_text(encoding="utf-8")

    def test_script_is_served_from_the_erp_path_and_always_rechecked(self):
        url = reverse("offline:service_worker")
        self.assertEqual(url, "/app/sw.js")  # its scope is the folder it is served from
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/javascript")
        self.assertEqual(response["Cache-Control"], "no-cache")
        # The only change is the number of days after which saved pages are deleted.
        self.assertEqual(
            response.content.decode(),
            self.source.replace("__WIPE_AFTER_DAYS__", str(settings.OFFLINE_WIPE_AFTER_DAYS)),
        )

    def test_script_paths_match_the_real_urls(self):
        self.assertEqual(js_constant(self.source, "APP_PATH"), reverse("dashboard:home"))
        self.assertEqual(js_constant(self.source, "OFFLINE_URL"), reverse("offline:page"))
        self.assertEqual(js_constant(self.source, "LOGIN_URL"), reverse("accounts:login"))
        self.assertEqual(js_constant(self.source, "LOGOUT_URL"), reverse("accounts:logout"))
        self.assertEqual(js_constant(self.source, "STATIC_PATH"), "/" + settings.STATIC_URL.lstrip("/"))
        self.assertEqual(js_constant(self.source, "SESSION_URL"), reverse("offline:session"))
        self.assertEqual(js_constant(self.source, "OUTBOX_URL"), reverse("offline:outbox_script"))
        self.assertIn('importScripts("' + reverse("offline:outbox_script") + '")', self.source)
        self.assertEqual(
            js_constant(OUTBOX_JS.read_text(encoding="utf-8"), "SESSION_URL"), reverse("offline:session")
        )

    def test_sign_in_sign_out_and_password_pages_are_never_saved(self):
        listed = re.search(r"const NEVER_SAVE = \[(.*?)\];", self.source, re.S).group(1)
        never = []
        for item in (part.strip() for part in listed.split(",")):
            never.append(item.strip('"') if item.startswith('"') else js_constant(self.source, item))
        for name in (
            "accounts:login",
            "accounts:logout",
            "accounts:password_change",
            "accounts:password_change_done",
        ):
            with self.subTest(url=name):
                self.assertIn(reverse(name), never)

    def test_page_script_uses_the_same_sign_in_and_sign_out_paths(self):
        source = STATIC_JS.read_text(encoding="utf-8")
        self.assertEqual(js_constant(source, "loginPath"), reverse("accounts:login"))
        self.assertEqual(js_constant(source, "logoutPath"), reverse("accounts:logout"))
        # The fallbacks used when the script tag carries no data attributes.
        for name in ("offline:waiting", "offline:session", "offline:page"):
            self.assertIn(reverse(name), source)

    def test_page_script_never_reads_a_form_property_that_a_field_can_hide(self):
        """A field called "method" (the payment method) hides form.method, and the script then fails.

        That made a delivery form with a payment go to the server the ordinary way when the server
        could not be reached, instead of being kept on the device.
        """
        source = STATIC_JS.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\bform\.(method|action|reset|submit|requestSubmit|target|name|id)\b(?!\s*=)", source),
            "read the form's attribute, or call the function from HTMLFormElement.prototype",
        )


class OfflinePageTests(TestCase):
    def test_offline_page_opens_without_signing_in(self):
        response = self.client.get(reverse("offline:page"))
        self.assertContains(response, "No connection")
        self.assertContains(response, "Try again")


class InstallLinksTests(TestCase):
    def test_sign_in_page_offers_the_manifest_icon_and_script(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn('<link rel="manifest" href="/app/manifest.webmanifest">', html)
        self.assertIn('<meta name="theme-color" content="#063B5C">', html)
        self.assertIn('<link rel="apple-touch-icon"', html)
        self.assertIn('data-worker="/app/sw.js"', html)
        self.assertIn('data-scope="/app/"', html)
        self.assertIn('data-offline-page="/app/offline/"', html)

    def test_app_pages_use_no_inline_script(self):
        # The security policy allows scripts from this site only.
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertNotIn("<script>", html)

    def test_public_website_is_not_part_of_the_app(self):
        html = self.client.get(reverse("website:home")).content.decode()
        self.assertNotIn("manifest", html)
        self.assertNotIn("pwa.js", html)


class FreshDataTests(TestCase):
    """The line in the menu that says when the saved pages were refreshed, and what counts as a refresh."""

    def test_the_profile_menu_has_the_saved_state_line_and_the_button(self):
        sync_roles()
        self.client.force_login(make_user("owner", OWNER_ADMIN))
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertIn("data-saved-state", html)
        self.assertIn("data-refresh-now", html)
        self.assertIn("Refresh now", html)

    def test_saving_pages_is_quiet_and_every_copy_of_the_line_is_filled_in(self):
        """The menu line says when it last finished; no progress message is put in front of the page."""
        page = STATIC_JS.read_text(encoding="utf-8")
        self.assertNotIn('showStatus("Saving pages', page)
        # The profile menu and the phone menu each hold a copy of the line and of the button.
        self.assertIn('querySelectorAll("[data-saved-state]")', page)
        self.assertIn('querySelectorAll("[data-refresh-now]")', page)
        lock = (STATIC_JS.parent / "lock.js").read_text(encoding="utf-8")
        self.assertIn('querySelectorAll("[data-device-lock]")', lock)

    def test_the_app_can_be_installed_from_the_profile_menu(self):
        """The browser's install event drives an Install app button in each copy of the profile lines."""
        page = STATIC_JS.read_text(encoding="utf-8")
        for needed in (
            "beforeinstallprompt",
            "appinstalled",
            'querySelectorAll("[data-install]")',
            ".prompt()",
        ):
            with self.subTest(needed=needed):
                self.assertIn(needed, page)

    def test_waiting_to_send_shows_in_the_menu_only_while_something_waits(self):
        page = STATIC_JS.read_text(encoding="utf-8")
        self.assertIn('querySelectorAll("[data-waiting-item]")', page)

    def test_every_menu_page_is_saved_from_the_list_the_menu_carries(self):
        """The sidebar shows only sections, so the pages to save come from the menu's list, not its links."""
        page = STATIC_JS.read_text(encoding="utf-8")
        self.assertIn('"[data-menu-pages]"', page)
        self.assertNotIn(".app-sidebar a[href", page)
        self.assertIn("aquasure.pagesSavedAt.v5", page)
        self.assertIn('const VERSION = "v5"', SERVICE_WORKER_FILE.read_text(encoding="utf-8"))

    def test_the_worker_marks_what_it_answers_from_saved_copies_and_the_page_script_reads_it(self):
        """If the two disagree, a refresh with the server down would look like a success."""
        worker = SERVICE_WORKER_FILE.read_text(encoding="utf-8")
        page = STATIC_JS.read_text(encoding="utf-8")
        header = "X-From-Saved-Copy"
        self.assertIn(header, worker)
        self.assertIn(header, page)

    def test_a_page_asked_for_in_the_background_gets_longer_than_a_page_somebody_waits_for(self):
        worker = SERVICE_WORKER_FILE.read_text(encoding="utf-8")
        slow = int(re.search(r"SLOW_SERVER_MS = (\d+)", worker).group(1))
        warm = int(re.search(r"WARM_FETCH_MS = (\d+)", worker).group(1))
        self.assertGreater(warm, slow)
        self.assertIn("warm ? WARM_FETCH_MS", worker)

    def test_a_slow_small_server_is_not_taken_for_one_that_cannot_be_reached(self):
        """The test site can take 10 to 15 seconds for a page; the notice is for real outages."""
        worker = SERVICE_WORKER_FILE.read_text(encoding="utf-8")
        self.assertGreaterEqual(int(re.search(r"SLOW_SERVER_MS = (\d+)", worker).group(1)), 20000)

    def test_the_page_script_asks_whether_the_server_is_back_while_the_device_is_behind(self):
        page = STATIC_JS.read_text(encoding="utf-8")
        pieces = ("BEHIND_KEY", "isBehind()", "RETURN_CHECK_MS", "exclusively(", "markBehind()", "answerFor(")
        for needed in pieces:
            with self.subTest(needed=needed):
                self.assertIn(needed, page)
