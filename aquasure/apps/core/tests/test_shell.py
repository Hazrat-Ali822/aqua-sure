"""The ERP shell: the phone menu, the sidebar sections with their top-bar tabs, and flash messages."""

import re

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.accounts.models import User


def render_shell(user, context=None, add_messages=()):
    request = RequestFactory().get(reverse("dashboard:home"))
    request.user = user
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    request.resolver_match = resolve(request.path)
    for add, text in add_messages:
        add(request, text)
    return render_to_string("app/shell.html", context, request=request)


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


class SidebarSectionTests(TestCase):
    """The sidebar is a flat list of sections; the open section's pages are tabs in the top bar."""

    def setUp(self):
        self.owner = User.objects.create_superuser("owner", password="a-long-test-password-1")

    @staticmethod
    def parts(page):
        sidebar = page.split('<aside class="app-sidebar"', 1)[1].split("</aside>", 1)[0]
        top_bar = page.split('<header class="app-topbar">', 1)[1].split("</header>", 1)[0]
        return sidebar, top_bar

    def test_sidebar_lists_the_sections_with_no_folding_groups(self):
        sidebar, _ = self.parts(render_shell(self.owner))
        self.assertNotIn("<details", sidebar.split('<div class="app-menu-account"', 1)[0])
        self.assertNotIn("app-nav-group", sidebar)
        nav = sidebar.split('<ul class="app-nav">', 1)[1].split("</ul>", 1)[0]
        labels = [line.strip() for line in re.sub(r"<[^>]+>", "\n", nav).splitlines() if line.strip()]
        self.assertEqual(
            labels,
            [
                "Home",
                "Waiting to send",
                "Buying",
                "Making",
                "Stock",
                "Ready bottles",
                "Selling",
                "Empty bottles",
                "Delivery",
                "Expenses and salary",
                "Profit and production",
                "Reports",
                "Setup",
                "For accountant",
                "Website messages",
            ],
        )

    def test_waiting_to_send_is_out_of_the_way_until_it_is_the_page_or_something_waits(self):
        sidebar, _ = self.parts(render_shell(self.owner))
        self.assertIn(f'<li data-waiting-item hidden><a href="{reverse("offline:waiting")}">', sidebar)
        sidebar, _ = self.parts(render_shell(self.owner, {"nav_key": "waiting"}))
        self.assertIn(f'<li><a href="{reverse("offline:waiting")}" aria-current="page">', sidebar)
        self.assertNotIn("data-waiting-item", sidebar)

    def test_home_has_no_tabs(self):
        _, top_bar = self.parts(render_shell(self.owner))
        self.assertNotIn("topbar-tabs", top_bar)

    def test_the_open_section_shows_its_pages_as_tabs(self):
        sidebar, top_bar = self.parts(render_shell(self.owner, {"nav_key": "invoices"}))
        # The section's link opens its first page; the mark says which section the page is in.
        self.assertIn(f'<a href="{reverse("sales:home")}" aria-current="true">', sidebar)
        self.assertIn('<nav class="topbar-tabs" aria-label="Selling pages">', top_bar)
        self.assertEqual(top_bar.count('aria-current="page"'), 1)
        self.assertIn(f'<a href="{reverse("sales:invoice_list")}" aria-current="page">Sales</a>', top_bar)
        # Sales shares a tab; the tab is marked as the group one is in, the page itself in the row below.
        self.assertIn(
            f'<a href="{reverse("sales:invoice_list")}" aria-current="true">Bills and orders</a>', top_bar
        )
        self.assertIn(f'<a href="{reverse("payments:account_list")}">Customer accounts</a>', top_bar)

    def test_a_page_with_no_section_of_its_own_has_no_tabs(self):
        _, top_bar = self.parts(render_shell(self.owner, {"nav_key": ""}))
        self.assertNotIn("topbar-tabs", top_bar)

    def test_the_menu_lists_every_page_for_saving_offline(self):
        sidebar, _ = self.parts(render_shell(self.owner))
        listed = re.search(r'data-menu-pages="([^"]*)"', sidebar).group(1).split()
        for name in (
            "sales:invoice_list",
            "payments:payment_list",
            "accounting:trial_balance",
            "audit:event_list",
        ):
            self.assertIn(reverse(name), listed)

    def test_a_long_row_of_tabs_scrolls_and_the_script_and_style_agree_on_the_hint(self):
        with open(finders.find("js/app.js"), encoding="utf-8") as script:
            source = script.read()
        with open(finders.find("css/app.css"), encoding="utf-8") as styles:
            css = styles.read()
        for name in ("has-more-left", "has-more-right"):
            self.assertIn(f'"{name}"', source)
            self.assertIn(f".topbar-tabs ul.{name}", css)
        self.assertIn("overflow-x: auto", css.split(".topbar-tabs ul {", 1)[1].split("}", 1)[0])

    def test_tabs_come_before_the_account_and_the_back_link_sits_under_them(self):
        page = render_shell(
            self.owner, {"nav_key": "invoices", "back_link": {"url": "/app/", "label": "Home"}}
        )
        _, top_bar = self.parts(page)
        self.assertLess(top_bar.index("topbar-tabs"), top_bar.index('class="app-account"'))
        self.assertLess(top_bar.index('class="app-account"'), top_bar.index("topbar-back"))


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
        markers = (
            "data-saved-state",
            "data-refresh-now",
            "data-device-lock-set",
            "data-device-lock-now",
            "data-install-now",
        )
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
