"""The ERP shell: the phone menu, and flash messages in the style of their level."""

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.accounts.models import User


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


class FlashMessageTests(TestCase):
    def render_with(self, *added):
        request = RequestFactory().get(reverse("dashboard:home"))
        request.user = User.objects.create_user("user", password="a-long-test-password-1")
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        request.resolver_match = resolve(request.path)
        for add, text in added:
            add(request, text)
        return render_to_string("app/shell.html", request=request)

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
