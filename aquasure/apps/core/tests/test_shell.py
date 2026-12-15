"""The ERP shell: the phone menu, folding sidebar groups, and flash messages in the style of their level."""

import re
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.accounts.models import User
from apps.core.templatetags.navigation import one_of

SHELL_SOURCE = Path(settings.BASE_DIR, "templates", "app", "shell.html").read_text(encoding="utf-8")


def render_shell(user, context=None, add_messages=()):
    request = RequestFactory().get(reverse("dashboard:home"))
    request.user = user
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    request.resolver_match = resolve(request.path)
    for add, text in add_messages:
        add(request, text)
    return render_to_string("app/shell.html", context, request=request)


def sidebar_groups(page):
    """Each sidebar group as (heading, is_open, holds_the_current_page)."""
    groups = []
    for chunk in page.split('<details class="app-nav-group"')[1:]:
        chunk = chunk.split("</details>", 1)[0]
        opening_tag, rest = chunk.split(">", 1)
        heading = re.search(r'<summary class="app-nav-label">([^<]+)', rest).group(1)
        groups.append((heading, "open" in opening_tag, 'aria-current="page"' in rest))
    return groups


class PhoneMenuTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("user", password="a-long-test-password-1"))

    def page(self):
        return self.client.get(reverse("dashboard:home")).content.decode()

    def test_menu_toggle_controls_the_menu_and_starts_hidden(self):
        page = self.page()
        self.assertIn('id="app-menu"', page)
        # The script reveals the button and turns the menu into a drawer; without it the
        # button stays hidden and the menu stays open in the page.
        self.assertIn(
            'class="app-menu-toggle" type="button" aria-expanded="true" aria-controls="app-menu" hidden', page
        )
        self.assertIn('<div class="app-menu" id="app-menu">', page)
        # Account links are in the top bar of the main content, not in the menu.
        self.assertLess(page.index('id="app-menu"'), page.index('id="main"'))
        self.assertLess(page.index('id="app-menu"'), page.index("Sign out"))
        self.assertLess(page.index("Sign out"), page.index('id="main"'))

    def test_drawer_has_a_labelled_close_button_and_a_hidden_backdrop(self):
        page = self.page()
        self.assertIn('class="app-menu-close" type="button" aria-label="Close menu"', page)
        self.assertLess(page.index('id="app-menu"'), page.index('class="app-menu-close"'))
        self.assertIn('<div class="app-menu-backdrop" hidden></div>', page)

    def test_script_is_an_external_file(self):
        page = self.page()
        self.assertIn('src="/static/js/app.js" defer', page)
        self.assertNotIn("<script>", page)
        self.assertIsNotNone(finders.find("js/app.js"))

    def test_open_drawer_makes_the_account_bar_inert_too(self):
        path = finders.find("js/app.js")
        with open(path, encoding="utf-8") as script:
            source = script.read()
        behind = source.split("const behind = [", 1)[1].split("]", 1)[0]
        self.assertIn('".app-topbar"', behind)
        self.assertIn('getElementById("main")', behind)
        self.assertIn('".app-sidebar-head"', behind)


class SidebarGroupTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser("owner", password="a-long-test-password-1")

    def test_groups_start_closed_and_open_on_click_without_javascript(self):
        groups = sidebar_groups(render_shell(self.owner))
        self.assertEqual(
            [heading for heading, _, _ in groups],
            [
                "Buying",
                "Making",
                "Stock",
                "Selling",
                "Delivery",
                "Expenses and salary",
                "Setup",
                "For accountant",
                "Other",
            ],
        )
        # <details> opens on click natively, so no script is needed.
        self.assertEqual([heading for heading, is_open, _ in groups if is_open], [])

    def test_the_group_holding_the_current_page_starts_open(self):
        nav_keys = sorted(set(re.findall(r'nav_key == "(\w+)"', SHELL_SOURCE)))
        self.assertIn("loads", nav_keys)
        for nav_key in nav_keys:
            with self.subTest(nav_key=nav_key):
                groups = sidebar_groups(render_shell(self.owner, {"nav_key": nav_key}))
                # Only the group holding the current page is open; top-level pages open none.
                for heading, is_open, holds_current in groups:
                    self.assertEqual(is_open, holds_current, heading)

    def test_one_of_matches_whole_keys_only(self):
        self.assertTrue(one_of("accounts", "payments accounts containers"))
        self.assertFalse(one_of("accounts", "chart_of_accounts periods"))
        self.assertFalse(one_of("", "loads drops"))
        self.assertFalse(one_of(None, "loads drops"))


class FlashMessageTests(TestCase):
    def render_with(self, *added):
        user = User.objects.create_user("user", password="a-long-test-password-1")
        return render_shell(user, add_messages=added)

    def test_each_message_is_shown_in_the_style_of_its_level(self):
        page = self.render_with(
            (messages.error, "Batch B-1 is not open for completion."),
            (messages.success, "Saved."),
            (messages.info, "Nothing to post."),
            (messages.warning, "Check the date."),
        )
        self.assertInHTML(
            '<div class="alert alert-error" role="alert">Batch B-1 is not open for completion.</div>', page
        )
        self.assertInHTML('<div class="alert alert-success" role="status">Saved.</div>', page)
        self.assertInHTML('<div class="alert alert-info" role="status">Nothing to post.</div>', page)
        self.assertInHTML('<div class="alert alert-info" role="status">Check the date.</div>', page)

    def test_message_text_is_escaped(self):
        page = self.render_with((messages.error, "<b>Load</b> is closed."))
        self.assertIn("&lt;b&gt;Load&lt;/b&gt; is closed.", page)
        self.assertNotIn("<b>Load</b>", page)


class AccountBarTests(TestCase):
    """The signed-in user's name, Change password and Sign out sit at the top right of the page."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("person", password="x-long-password-1", first_name="Asad")

    def test_account_controls_are_in_the_top_bar_and_the_phone_menu_only(self):
        page = render_shell(self.user)
        sidebar = page.split('<aside class="app-sidebar"', 1)[1].split("</aside>", 1)[0]
        # On phones the top bar is hidden and the same links sit at the foot of the menu.
        nav, phone_account = sidebar.split('<div class="app-menu-account"', 1)
        before_main, main = page.split('<main class="app-main"', 1)
        top_bar = before_main.split('<header class="app-topbar">', 1)[1].split("</header>", 1)[0]
        for text in ("Asad", "Change password", "Sign out"):
            self.assertNotIn(text, nav)
            self.assertIn(text, phone_account)
            self.assertNotIn(text, main)
        self.assertIn("Asad", top_bar)
        self.assertIn('role="group" aria-label="Your account"', top_bar)
        self.assertIn(reverse("accounts:password_change"), top_bar)
        self.assertIn(f'<form method="post" action="{reverse("accounts:logout")}">', top_bar)
        self.assertIn("csrfmiddlewaretoken", top_bar)

    def test_what_is_saved_on_this_device_and_the_pin_live_in_the_profile(self):
        """Refresh now and the PIN are in the profile menu and the phone menu's account group, not loose."""
        page = render_shell(self.user)
        sidebar = page.split('<aside class="app-sidebar"', 1)[1].split("</aside>", 1)[0]
        nav, phone_account = sidebar.split('<div class="app-menu-account"', 1)
        before_main, main = page.split('<main class="app-main"', 1)
        top_bar = before_main.split('<header class="app-topbar">', 1)[1].split("</header>", 1)[0]
        markers = ("data-saved-state", "data-refresh-now", "data-device-lock-set", "data-device-lock-now")
        for marker in markers:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, nav)
                self.assertNotIn(marker, main)
                self.assertIn(marker, phone_account)
                self.assertIn(marker, top_bar)
        # In the top bar they are in the menu the name opens, above Change password and Sign out.
        panel = top_bar.split('<details class="account-menu">', 1)[1]
        self.assertLess(panel.index("data-refresh-now"), panel.index("Change password"))
        self.assertLess(panel.index("data-device-lock-set"), panel.index("Sign out"))

    def test_account_bar_comes_before_the_page_content(self):
        page = render_shell(self.user, add_messages=[(messages.success, "Saved.")])
        # The bar is outside <main>, so "skip to content" lands on the page content, not on it.
        self.assertLess(page.index('class="app-account"'), page.index('<main class="app-main"'))
        self.assertNotIn('class="app-account"', page.split('<main class="app-main"', 1)[1])
        self.assertLess(page.index('class="app-account"'), page.index("Saved."))
