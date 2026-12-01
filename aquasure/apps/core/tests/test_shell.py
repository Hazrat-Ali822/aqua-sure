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
        # Account links are inside the menu, before the main content.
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


class SidebarGroupTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser("owner", password="a-long-test-password-1")

    def test_groups_start_closed_and_open_on_click_without_javascript(self):
        groups = sidebar_groups(render_shell(self.owner))
        self.assertEqual(
            [heading for heading, _, _ in groups],
            [
                "Sales",
                "Routes",
                "Accounting",
                "Payroll",
                "Purchasing",
                "Production",
                "Inventory",
                "Master data",
                "Administration",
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
