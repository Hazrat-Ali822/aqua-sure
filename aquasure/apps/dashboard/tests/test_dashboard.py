from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User
from apps.website.models import Enquiry


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sync_roles", stdout=StringIO())
        Enquiry.objects.create(name="Lead", phone="0300 1234567")

    def login_with_role(self, role=None):
        user = User.objects.create_user("person", password="x-long-password-1")
        if role:
            user.groups.add(Group.objects.get(name=role))
        self.client.force_login(user)
        return user

    def test_anonymous_user_is_sent_to_login(self):
        url = reverse("dashboard:home")
        self.assertRedirects(self.client.get(url), reverse("accounts:login") + "?next=" + url)

    def test_user_without_role_sees_guidance_and_no_tiles(self):
        self.login_with_role()
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, "No role is assigned to your account yet.")
        self.assertEqual(response.context["tiles"], [])
        self.assertNotContains(response, reverse("audit:event_list"))

    def test_sales_officer_sees_enquiry_tile_but_not_audit_log(self):
        self.login_with_role(roles.SALES_OFFICER)
        response = self.client.get(reverse("dashboard:home"))
        labels = [tile["label"] for tile in response.context["tiles"]]
        self.assertEqual(labels, ["New website enquiries"])
        self.assertEqual(response.context["tiles"][0]["value"], 1)
        self.assertContains(response, reverse("website_staff:enquiry_list"))
        self.assertNotContains(response, reverse("audit:event_list"))

    def test_owner_sees_both_tiles_and_role_name(self):
        self.login_with_role(roles.OWNER_ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(len(response.context["tiles"]), 2)
        self.assertContains(response, roles.OWNER_ADMIN)
