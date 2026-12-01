import csv
import io
import unittest
from datetime import timedelta

from django.contrib.auth.models import Permission
from django.db import DatabaseError, connection, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent, ImmutableRecordError
from apps.audit.services import record_event


class RecordEventTests(TestCase):
    def test_records_actor_object_and_ip(self):
        user = User.objects.create_user("owner", password="x-long-password-1")
        request = RequestFactory().get("/", REMOTE_ADDR="203.0.113.5")
        event = record_event(AuditEvent.Action.ROLES_SYNCED, actor=user, request=request, obj=user)
        self.assertEqual(event.actor_username, "owner")
        self.assertEqual(event.object_type, "accounts.user")
        self.assertEqual(event.object_id, str(user.pk))
        self.assertEqual(event.ip_address, "203.0.113.5")

    def test_invalid_ip_is_stored_as_null(self):
        request = RequestFactory().get("/", REMOTE_ADDR="not-an-ip")
        event = record_event(AuditEvent.Action.LOGIN_FAILED, request=request, username="x")
        self.assertIsNone(event.ip_address)

    def test_long_username_is_truncated(self):
        event = record_event(AuditEvent.Action.LOGIN_FAILED, username="u" * 500)
        self.assertEqual(len(event.actor_username), 150)


class ImmutabilityTests(TestCase):
    def setUp(self):
        self.event = record_event(AuditEvent.Action.LOGIN_FAILED, username="someone")

    def test_saving_an_existing_event_is_rejected(self):
        self.event.actor_username = "changed"
        with self.assertRaises(ImmutableRecordError):
            self.event.save()

    def test_deleting_an_event_is_rejected(self):
        with self.assertRaises(ImmutableRecordError):
            self.event.delete()

    def test_bulk_update_and_delete_are_rejected(self):
        with self.assertRaises(ImmutableRecordError):
            AuditEvent.objects.update(actor_username="changed")
        with self.assertRaises(ImmutableRecordError):
            AuditEvent.objects.all().delete()
        self.assertEqual(AuditEvent.objects.get().actor_username, "someone")

    def test_users_with_audit_history_cannot_be_deleted(self):
        user = User.objects.create_user("history", password="x-long-password-1")
        record_event(AuditEvent.Action.PASSWORD_CHANGED, actor=user)
        with self.assertRaises(ProtectedError), transaction.atomic():
            user.delete()
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    @unittest.skipUnless(connection.vendor == "postgresql", "database trigger exists on PostgreSQL only")
    def test_database_trigger_blocks_raw_update_and_delete(self):
        for sql in (
            "UPDATE audit_auditevent SET actor_username = 'changed'",
            "DELETE FROM audit_auditevent",
        ):
            with (
                self.subTest(sql=sql),
                self.assertRaises(DatabaseError),
                transaction.atomic(),
                connection.cursor() as cursor,
            ):
                cursor.execute(sql)
        self.assertEqual(AuditEvent.objects.get().actor_username, "someone")


class AuditLogViewTests(TestCase):
    def setUp(self):
        self.url = reverse("audit:event_list")
        self.user = User.objects.create_user("viewer", password="x-long-password-1")

    def grant_view_permission(self):
        self.user.user_permissions.add(Permission.objects.get(codename="view_auditevent"))

    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("accounts:login") + "?next=" + self.url)

    def test_user_without_permission_is_forbidden(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_user_with_permission_sees_events_and_can_filter(self):
        self.grant_view_permission()
        record_event(AuditEvent.Action.LOGIN_FAILED, username="intruder")
        self.client.force_login(self.user)

        response = self.client.get(self.url, {"action": AuditEvent.Action.LOGIN_FAILED})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "intruder")
        self.assertTrue(all(e.action == AuditEvent.Action.LOGIN_FAILED for e in response.context["events"]))

    def test_unknown_filter_value_is_ignored(self):
        self.grant_view_permission()
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"action": "'; DROP TABLE audit_auditevent; --"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_action"], "")

    def test_no_add_change_or_delete_permissions_exist(self):
        codenames = set(
            Permission.objects.filter(content_type__app_label="audit").values_list("codename", flat=True)
        )
        self.assertEqual(codenames, {"view_auditevent"})


class AuditReviewTests(TestCase):
    """Sprint 6 audit review: filters, event details and a safe CSV export."""

    def setUp(self):
        self.user = User.objects.create_user("reviewer", password="x-long-password-1")
        self.user.user_permissions.add(Permission.objects.get(codename="view_auditevent"))
        self.client.force_login(self.user)
        self.edit = record_event(
            AuditEvent.Action.RECORD_UPDATED,
            username="=cmd|' /C calc'!A0",
            details={"changes": {"name": ["Old shop", "New <b>shop</b>"]}},
        )
        record_event(AuditEvent.Action.LOGIN_FAILED, username="intruder")

    def test_filters_by_user_and_date(self):
        url = reverse("audit:event_list")
        response = self.client.get(url, {"user": "intrud"})
        self.assertEqual([e.actor_username for e in response.context["events"]], ["intruder"])
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = self.client.get(url, {"start": tomorrow})
        self.assertEqual(list(response.context["events"]), [])

    def test_detail_shows_changes_escaped(self):
        response = self.client.get(reverse("audit:event_detail", args=[self.edit.pk]))
        self.assertContains(response, "Old shop")
        self.assertContains(response, "New &lt;b&gt;shop&lt;/b&gt;")
        self.assertNotContains(response, "<b>shop</b>")

    def test_csv_export_neutralises_formulas(self):
        response = self.client.get(reverse("audit:event_list"), {"format": "csv"})
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        users = [row[2] for row in rows[1:]]
        self.assertIn("'=cmd|' /C calc'!A0", users)
        self.assertNotIn("=cmd|' /C calc'!A0", users)

    def test_export_needs_permission(self):
        self.client.force_login(User.objects.create_user("nobody", password="x-long-password-1"))
        self.assertEqual(self.client.get(reverse("audit:event_list"), {"format": "csv"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("audit:event_detail", args=[self.edit.pk])).status_code, 403)
