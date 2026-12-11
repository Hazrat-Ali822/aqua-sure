from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.website.models import Enquiry

VALID_ENQUIRY = {
    "name": "Test Customer",
    "phone": "0300 1234567",
    "email": "customer@example.com",
    "area": "Test Town",
    "enquiry_type": "office",
    "message": "We need weekly delivery for 10 staff.",
}


class PublicPageTests(TestCase):
    def test_every_page_renders_with_brand_fonts_and_heading(self):
        pages = {
            "website:home": "Pure Confidence.",
            "website:products": "Purified water in the size you need.",
            "website:process": "From source water to sealed bottle.",
            "website:delivery": "Reliable delivery, planned around you.",
            "website:contact": "set up your water supply",
        }
        for name, heading in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, heading)
                self.assertContains(response, "family=Inter:wght@400;500;600&family=Manrope:wght@600;700;800")

    def test_current_page_is_marked_in_navigation(self):
        response = self.client.get(reverse("website:products"))
        self.assertContains(response, 'href="/products/" aria-current="page"')

    def test_templates_use_no_inline_scripts_or_styles(self):
        for name in ("website:home", "website:contact", "accounts:login"):
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                self.assertNotIn("<script>", html)
                self.assertNotIn("style=", html)
                self.assertNotIn("<style", html)

    def test_unknown_page_returns_branded_404(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)

    @override_settings(BUSINESS={"phone": "", "whatsapp": "", "email": "", "address": "", "hours": ""})
    def test_contact_details_are_hidden_when_not_configured(self):
        response = self.client.get(reverse("website:contact"))
        self.assertNotContains(response, "tel:")
        self.assertNotContains(response, "Call us")
        self.assertNotContains(response, "Contact details")

    @override_settings(
        BUSINESS={
            "phone": "+92 300 0000001",
            "whatsapp": "+92 300 0000002",
            "email": "",
            "address": "",
            "hours": "",
        }
    )
    def test_configured_contact_details_are_shown(self):
        response = self.client.get(reverse("website:contact"))
        self.assertContains(response, "tel:+923000000001")
        self.assertContains(response, "https://wa.me/923000000002")

    def test_owner_phone_number_is_on_every_public_page_and_dials(self):
        pages = ("website:home", "website:products", "website:process", "website:delivery", "website:contact")
        for name in pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                # Top bar, footer and (on the contact page) the contact list all carry the number.
                self.assertContains(response, 'class="topbar-call" href="tel:03491804120"')
                self.assertContains(response, "Call us: <strong>0349 1804120</strong>")
                self.assertContains(response, '<a href="tel:03491804120">0349 1804120</a>')

    def test_brand_logo_is_the_aqua_sure_drop_in_the_site_blue(self):
        response = self.client.get(reverse("website:home"))
        # One in the header and one in the footer.
        self.assertContains(response, '<span class="brand-name">Aqua Sure</span>', count=2)
        self.assertContains(response, 'd="M20 7C20 7 11 16.5', count=2)  # the drop, in header and footer
        self.assertNotContains(response, "#3D2674")  # not the label's purple
        self.assertNotContains(response, "AQUA<span>")


class EnquiryFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("website:contact")

    def test_valid_enquiry_is_saved_and_redirects_with_confirmation(self):
        response = self.client.post(self.url, VALID_ENQUIRY, follow=True)
        self.assertRedirects(response, self.url + "#enquiry")
        self.assertContains(response, "Our team will contact you shortly.")
        enquiry = Enquiry.objects.get()
        self.assertEqual(enquiry.status, Enquiry.Status.NEW)
        self.assertEqual(enquiry.enquiry_type, Enquiry.Type.OFFICE)

    def test_invalid_phone_is_rejected_with_accessible_error(self):
        response = self.client.post(self.url, {**VALID_ENQUIRY, "phone": "call me"})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Enter a valid phone number", status_code=400)
        self.assertContains(response, 'aria-describedby="id_phone-error"', status_code=400)
        self.assertContains(response, 'aria-invalid="true"', status_code=400)
        self.assertFalse(Enquiry.objects.exists())

    def test_missing_required_fields_are_rejected(self):
        response = self.client.post(self.url, {"enquiry_type": "home"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Enquiry.objects.exists())

    def test_unknown_enquiry_type_is_rejected(self):
        response = self.client.post(self.url, {**VALID_ENQUIRY, "enquiry_type": "wholesale-hack"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Enquiry.objects.exists())

    def test_overlong_message_is_rejected(self):
        response = self.client.post(self.url, {**VALID_ENQUIRY, "message": "x" * 2001})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Enquiry.objects.exists())

    def test_honeypot_submissions_look_successful_but_are_not_stored(self):
        response = self.client.post(self.url, {**VALID_ENQUIRY, "website": "https://spam.example"})
        self.assertRedirects(response, self.url + "#enquiry", fetch_redirect_response=False)
        self.assertFalse(Enquiry.objects.exists())

    @override_settings(ENQUIRY_RATE_LIMIT=2)
    def test_rate_limit_blocks_further_submissions_from_same_ip(self):
        self.client.post(self.url, VALID_ENQUIRY)
        self.client.post(self.url, VALID_ENQUIRY)
        response = self.client.post(self.url, VALID_ENQUIRY)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many enquiries", status_code=429)
        self.assertEqual(Enquiry.objects.count(), 2)

    def test_csrf_token_is_required(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(self.url, VALID_ENQUIRY)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Enquiry.objects.exists())

    def test_type_query_parameter_preselects_a_valid_choice_only(self):
        response = self.client.get(self.url, {"type": "event"})
        self.assertEqual(response.context["form"].initial["enquiry_type"], "event")
        response = self.client.get(self.url, {"type": "<script>"})
        self.assertEqual(response.context["form"].initial["enquiry_type"], "home")

    def test_only_get_and_post_are_allowed(self):
        self.assertEqual(self.client.put(self.url).status_code, 405)


class StaffEnquiryListTests(TestCase):
    def setUp(self):
        self.url = reverse("website_staff:enquiry_list")
        self.user = User.objects.create_user("sales", password="x-long-password-1")
        Enquiry.objects.create(name="<script>alert(1)</script>", phone="0300 1234567", message="<b>bold</b>")

    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("accounts:login") + "?next=" + self.url)

    def test_user_without_permission_is_forbidden(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_permitted_user_sees_enquiries_with_content_escaped(self):
        self.user.user_permissions.add(Permission.objects.get(codename="view_enquiry"))
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_status_filter_applies_when_chosen(self):
        self.user.user_permissions.add(Permission.objects.get(codename="view_enquiry"))
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(self.url), '<form method="get" class="filter-bar list-filters" data-auto-submit>'
        )
