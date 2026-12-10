import re
from io import StringIO
from unittest import mock

from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts import roles
from apps.accounts.models import User
from apps.audit.models import AuditEvent


def sync_roles():
    call_command("sync_roles", stdout=StringIO())


class SyncRolesTests(TestCase):
    @staticmethod
    def group_permissions(name):
        group = Group.objects.get(name=name)
        return {
            f"{p.content_type.app_label}.{p.codename}"
            for p in group.permissions.select_related("content_type")
        }

    def test_creates_every_srs_role_with_exactly_its_permissions(self):
        sync_roles()
        self.assertEqual(Group.objects.count(), len(roles.ROLE_PERMISSIONS))
        for role, permissions in roles.ROLE_PERMISSIONS.items():
            with self.subTest(role=role):
                self.assertEqual(self.group_permissions(role), set(permissions))

    def test_no_role_lists_a_permission_twice(self):
        # Permission bundles overlap (a "manage" bundle includes "view"), so a repeat is easy to make.
        for role, permissions in roles.ROLE_PERMISSIONS.items():
            with self.subTest(role=role):
                self.assertEqual(len(permissions), len(set(permissions)))

    def test_reported_permission_count_is_what_each_role_receives(self):
        output = StringIO()
        call_command("sync_roles", stdout=output)
        line = re.compile(r"^(.+): (?:created|updated), (\d+) permission", re.MULTILINE)
        reported = dict(line.findall(output.getvalue()))
        self.assertEqual(set(reported), set(roles.ROLE_PERMISSIONS))
        for role, count in reported.items():
            with self.subTest(role=role):
                self.assertEqual(int(count), Group.objects.get(name=role).permissions.count())

    def test_no_role_can_delete_records(self):
        for role, permissions in roles.ROLE_PERMISSIONS.items():
            with self.subTest(role=role):
                self.assertFalse([p for p in permissions if ".delete_" in p])

    def test_is_idempotent_and_removes_permissions_not_in_the_mapping(self):
        sync_roles()
        salesman = Group.objects.get(name=roles.SALESMAN)
        salesman.permissions.add(Permission.objects.get(codename="view_auditevent"))
        sync_roles()
        self.assertEqual(Group.objects.count(), len(roles.ROLE_PERMISSIONS))
        self.assertEqual(self.group_permissions(roles.SALESMAN), set(roles.ROLE_PERMISSIONS[roles.SALESMAN]))

    def test_is_audited(self):
        sync_roles()
        event = AuditEvent.objects.get(action=AuditEvent.Action.ROLES_SYNCED)
        self.assertIn(roles.OWNER_ADMIN, event.details["roles"])

    def test_unknown_permission_fails_without_partial_changes(self):
        broken = {roles.OWNER_ADMIN: ("audit.view_auditevent",), roles.AUDITOR: ("audit.no_such_permission",)}
        with (
            mock.patch("apps.accounts.management.commands.sync_roles.ROLE_PERMISSIONS", broken),
            self.assertRaises(CommandError),
        ):
            sync_roles()
        self.assertFalse(Group.objects.exists())

    def test_role_permissions_are_enforced_through_group_membership(self):
        sync_roles()
        auditor = User.objects.create_user("auditor", password="x-long-password-1")
        auditor.groups.add(Group.objects.get(name=roles.AUDITOR))
        auditor = User.objects.get(pk=auditor.pk)  # fresh instance, no permission cache
        self.assertTrue(auditor.has_perm("audit.view_auditevent"))
        self.assertFalse(auditor.has_perm("accounts.add_user"))
        self.assertFalse(auditor.has_perm("website.change_enquiry"))
