"""Extra access for one person (Setup > Users): the table, what it grants, and that it grants nothing else."""

from itertools import pairwise

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts import access, roles
from apps.accounts.models import User
from apps.accounts.tests.test_users import NEW_PASSWORD, UsersTestCase, can_sign_in, new_user_data
from apps.audit.models import AuditEvent
from apps.core.menu import build_menu
from apps.core.tests.helpers import make_user, sync_roles
from apps.customers.models import Customer
from apps.customers.tests.test_customers import customer_post

# Things the table must never give: they stay with the roles (see the note above ACCESS_AREAS).
HELD_BACK = (
    "delete_",
    "accounts.",
    "approve_",
    "pay_",
    "settle_",
    "close_",
    "reopen_",
    "reverse_",
    "waive_",
    "issue_",
    "check_in",
    "manage_all",
    "add_productprice",
    "change_productprice",
    "add_stockmovement",
    "journalentry",
)


def all_names():
    return [name for area in roles.ACCESS_AREAS for level in area.levels for name in area.permissions(level)]


class AccessMapTests(TestCase):
    def test_every_name_is_a_permission_that_exists(self):
        for area in roles.ACCESS_AREAS:
            names = set(area.permissions(area.levels[-1]))
            with self.subTest(area=area.key):
                self.assertEqual(len(access.find_permissions(names)), len(names))

    def test_a_name_that_does_not_exist_is_refused_not_ignored(self):
        with self.assertRaises(ImproperlyConfigured):
            access.find_permissions({"customers.view_nothing_at_all"})

    def test_nothing_that_stays_with_the_roles_can_be_given(self):
        for name in all_names():
            with self.subTest(name=name):
                self.assertFalse([word for word in HELD_BACK if word in name], name)

    def test_no_permission_belongs_to_two_areas(self):
        seen: dict[str, str] = {}
        for area in roles.ACCESS_AREAS:
            for name in area.permissions(area.levels[-1]):
                self.assertNotIn(name, seen, f"{name} is in {seen.get(name)} and {area.key}")
                seen[name] = area.key

    def test_each_level_includes_the_ones_before_it_and_starts_with_view(self):
        for area in roles.ACCESS_AREAS:
            with self.subTest(area=area.key):
                self.assertEqual(area.levels[0], roles.ACCESS_VIEW)
                steps = [set(area.permissions(level)) for level in area.levels]
                for lower, higher in pairwise(steps):
                    self.assertLess(lower, higher)
                self.assertTrue(all(name.split(".")[1].startswith("view_") for name in area.view))

    def test_keys_and_labels_are_not_repeated(self):
        keys = [area.key for area in roles.ACCESS_AREAS]
        labels = [area.label for area in roles.ACCESS_AREAS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(labels), len(set(labels)))

    def test_an_area_shows_only_the_levels_it_has(self):
        by_key = {area.key: area for area in roles.ACCESS_AREAS}
        self.assertEqual([value for value, _ in access.choices(by_key["prices"])], ["", "view"])
        self.assertEqual([value for value, _ in access.choices(by_key["sales"])], ["", "view", "add"])
        self.assertEqual(
            [value for value, _ in access.choices(by_key["customers"])], ["", "view", "add", "change"]
        )
        self.assertEqual(by_key["enquiries"].level_label("change"), "View and edit")
        self.assertEqual(by_key["customers"].level_label("change"), "View, add and edit")


class WhatEachLevelAllowsTests(TestCase):
    """A person with no role at all, given one area: the real pages open, or are refused."""

    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.customer = Customer.objects.create(customer_code="C-1", name="Existing Clinic")

    def sign_in_with(self, **levels):
        person = make_user("pat")
        access.save_levels(person, levels)
        self.client.force_login(person)
        return person

    def test_a_person_with_nothing_can_open_no_page_of_the_area(self):
        self.sign_in_with()
        self.assertEqual(self.client.get(reverse("customers:customer_list")).status_code, 403)

    def test_view_only_lets_them_look_and_nothing_more(self):
        self.sign_in_with(customers="view")
        listing = self.client.get(reverse("customers:customer_list"))
        self.assertContains(listing, "Existing Clinic")
        self.assertNotContains(listing, reverse("customers:customer_create"))
        self.assertNotContains(listing, reverse("customers:customer_update", args=[self.customer.pk]))
        edit = reverse("customers:customer_update", args=[self.customer.pk])
        for url in (reverse("customers:customer_create"), edit):
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 403)
        self.assertEqual(Customer.objects.count(), 1)

    def test_add_lets_them_make_new_records_but_not_change_old_ones(self):
        self.sign_in_with(customers="add")
        listing = self.client.get(reverse("customers:customer_list"))
        self.assertContains(listing, reverse("customers:customer_create"))
        response = self.client.post(reverse("customers:customer_create"), customer_post([]))
        self.assertRedirects(response, reverse("customers:customer_list"))
        self.assertTrue(Customer.objects.filter(customer_code="C-100").exists())
        edit = reverse("customers:customer_update", args=[self.customer.pk])
        self.assertEqual(self.client.get(edit).status_code, 403)
        self.assertEqual(self.client.post(edit, customer_post([], customer_code="C-1")).status_code, 403)

    def test_edit_lets_them_change_a_record_and_turn_it_off(self):
        self.sign_in_with(customers="change")
        edit = reverse("customers:customer_update", args=[self.customer.pk])
        self.assertContains(self.client.get(reverse("customers:customer_list")), edit)
        data = customer_post([], customer_code="C-1", name="Renamed Clinic")
        del data["active"]  # turned off
        self.assertRedirects(self.client.post(edit, data), reverse("customers:customer_list"))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.name, "Renamed Clinic")
        self.assertFalse(self.customer.active)

    def test_the_menu_shows_the_page_and_only_that_page(self):
        person = self.sign_in_with(customers="view")
        pages = build_menu(person)["pages"]
        self.assertIn(reverse("customers:customer_list"), pages)
        for other in ("suppliers:supplier_list", "accounts:user_list", "sales:invoice_list"):
            self.assertNotIn(reverse(other), pages)

    def test_one_area_does_not_open_another(self):
        self.sign_in_with(customers="change")
        for name in ("suppliers:supplier_list", "suppliers:supplier_create", "accounts:user_list"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_an_area_with_a_document_and_no_edit_gives_view_and_add(self):
        person = self.sign_in_with(sales="add", returns="view")
        self.assertTrue(person.has_perm("sales.view_salesinvoice"))
        self.assertTrue(person.has_perm("sales.add_salesinvoice"))
        self.assertTrue(person.has_perm("sales.view_salesreturn"))
        self.assertFalse(person.has_perm("sales.add_salesreturn"))

    def test_it_adds_to_a_role_and_does_not_replace_it(self):
        person = self.sign_in_with(suppliers="change")
        person.groups.add(Group.objects.get(name=roles.SALESMAN))
        person = User.objects.get(pk=person.pk)
        self.assertTrue(person.has_perm("suppliers.change_supplier"))
        self.assertTrue(person.has_perm("customers.view_customer"))  # from the role
        self.assertFalse(person.has_perm("customers.add_customer"))

    def test_nothing_can_be_deleted_whatever_the_levels(self):
        levels = {area.key: area.levels[-1] for area in roles.ACCESS_AREAS}
        person = self.sign_in_with(**levels)
        held = {name for name in access.permission_names(person) if ".delete_" in name}
        self.assertEqual(held, set())

    def test_the_roles_are_not_changed_by_giving_access(self):
        before = {
            group.name: set(group.permissions.values_list("pk", flat=True)) for group in Group.objects.all()
        }
        self.sign_in_with(**{area.key: area.levels[-1] for area in roles.ACCESS_AREAS})
        after = {
            group.name: set(group.permissions.values_list("pk", flat=True)) for group in Group.objects.all()
        }
        self.assertEqual(before, after)


class KeepingAndLoweringTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sync_roles()

    def test_lowering_a_level_takes_the_higher_permissions_away(self):
        person = make_user("pat")
        access.save_levels(person, {"customers": "change"})
        access.save_levels(person, {"customers": "view"})
        self.assertEqual(
            sorted(access.permission_names(person)),
            ["customers.view_customer", "customers.view_customeraddress"],
        )
        self.assertEqual(access.levels_of(person)["customers"], "view")

    def test_choosing_nothing_takes_the_whole_area_away(self):
        person = make_user("pat")
        access.save_levels(person, {"customers": "change", "suppliers": "view"})
        access.save_levels(person, {"suppliers": "view"})
        self.assertEqual(
            sorted(access.permission_names(person)),
            ["suppliers.view_supplier", "suppliers.view_suppliercontact"],
        )

    def test_a_permission_given_outside_the_table_is_kept(self):
        person = make_user("pat")
        person.user_permissions.add(Permission.objects.get(codename="view_user"))
        access.save_levels(person, {"customers": "view"})
        access.save_levels(person, {})
        self.assertEqual(sorted(access.permission_names(person)), ["accounts.view_user"])

    def test_a_part_of_a_level_does_not_count_as_the_level(self):
        person = make_user("pat")
        person.user_permissions.add(Permission.objects.get(codename="view_customer"))
        self.assertEqual(access.levels_of(person)["customers"], "")

    def test_syncing_the_roles_leaves_it_in_place(self):
        person = make_user("pat")
        access.save_levels(person, {"customers": "add"})
        sync_roles()
        self.assertEqual(access.levels_of(person)["customers"], "add")

    def test_the_text_for_the_list_and_the_log(self):
        person = make_user("pat")
        self.assertEqual(access.access_text(person), "")
        access.save_levels(person, {"customers": "view", "sales": "add"})
        self.assertEqual(access.access_text(person), "Sales: View and add new; Customers: View only")


class UsersFormsGiveAccessTests(UsersTestCase):
    def test_the_new_user_page_shows_the_table(self):
        response = self.client.get(reverse("accounts:user_create"))
        self.assertContains(response, "Extra access")
        self.assertContains(response, 'name="access_customers"')
        self.assertContains(response, "View, add and edit")

    def test_a_person_can_be_made_with_access_and_no_role(self):
        response = self.client.post(
            reverse("accounts:user_create"), new_user_data(roles=[], access_customers="view")
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        person = User.objects.get(username="bilal")
        self.assertEqual(list(person.groups.all()), [])
        self.assertTrue(person.has_perm("customers.view_customer"))
        self.assertFalse(person.has_perm("customers.add_customer"))
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_id=str(person.pk))
        self.assertEqual(event.details["extra access"], "Customers: View only")

    def test_a_role_and_access_can_be_given_together(self):
        self.client.post(
            reverse("accounts:user_create"), new_user_data(access_suppliers="change", access_prices="view")
        )
        person = User.objects.get(username="bilal")
        self.assertEqual([group.name for group in person.groups.all()], [roles.SALESMAN])
        self.assertTrue(person.has_perm("suppliers.change_supplier"))

    def test_a_person_with_no_role_and_no_access_is_refused(self):
        response = self.client.post(reverse("accounts:user_create"), new_user_data(roles=[]))
        self.assertContains(response, "Choose at least one role, or give some access below.", status_code=400)
        self.assertFalse(User.objects.filter(username="bilal").exists())

    def test_a_level_the_area_does_not_have_is_refused(self):
        for area, level in (("prices", "change"), ("customers", "delete"), ("sales", "change")):
            with self.subTest(area=area, level=level):
                response = self.client.post(
                    reverse("accounts:user_create"), new_user_data(**{f"access_{area}": level})
                )
                self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="bilal").exists())

    def test_the_edit_page_shows_the_level_the_person_has(self):
        access.save_levels(self.salesman, {"suppliers": "add"})
        response = self.client.get(reverse("accounts:user_update", args=[self.salesman.pk]))
        html = response.content.decode()
        select = html.split('name="access_suppliers"')[1].split("</select>")[0]
        self.assertIn('value="add" selected', select)
        self.assertNotIn('value="" selected', select)
        other = html.split('name="access_customers"')[1].split("</select>")[0]
        self.assertIn('value="" selected', other)

    def test_changing_the_levels_changes_what_the_person_may_do_and_is_logged(self):
        access.save_levels(self.salesman, {"suppliers": "view"})
        data = self.edit_data(self.salesman, access_suppliers="change", access_customers="add")
        response = self.client.post(reverse("accounts:user_update", args=[self.salesman.pk]), data)
        self.assertRedirects(response, reverse("accounts:user_list"))
        person = User.objects.get(pk=self.salesman.pk)
        self.assertTrue(person.has_perm("suppliers.change_supplier"))
        self.assertTrue(person.has_perm("customers.add_customer"))
        event = AuditEvent.objects.get(
            action=AuditEvent.Action.RECORD_UPDATED, object_id=str(self.salesman.pk)
        )
        self.assertEqual(
            event.details["changes"]["extra access"],
            ["Suppliers: View only", "Customers: View and add new; Suppliers: View, add and edit"],
        )

    def test_an_edit_that_leaves_every_box_empty_takes_the_access_away(self):
        access.save_levels(self.salesman, {"suppliers": "change"})
        self.client.post(
            reverse("accounts:user_update", args=[self.salesman.pk]), self.edit_data(self.salesman)
        )
        self.assertEqual(access.access_text(User.objects.get(pk=self.salesman.pk)), "")

    def test_the_owner_cannot_change_their_own_access(self):
        url = reverse("accounts:user_update", args=[self.owner.pk])
        select_tag = self.client.get(url).content.decode().split('name="access_customers"')[1].split(">")[0]
        self.assertIn("disabled", select_tag)
        self.client.post(url, self.edit_data(self.owner, access_customers="view"))
        self.assertEqual(access.access_text(User.objects.get(pk=self.owner.pk)), "")

    def test_the_setup_account_is_still_not_changed_here(self):
        response = self.client.post(
            reverse("accounts:user_update", args=[self.root.pk]), {"access_customers": "view"}
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.assertEqual(access.access_text(self.root), "")

    def test_the_list_shows_the_extra_access_and_costs_no_more_queries_for_more_people(self):
        access.save_levels(self.salesman, {"customers": "view", "suppliers": "change"})
        listing = self.client.get(reverse("accounts:user_list"))
        self.assertContains(listing, "Customers: View only; Suppliers: View, add and edit")

        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)
            return len(queries)

        short = count()
        for number in range(6):
            person = make_user(f"more{number}", roles.DRIVER)
            access.save_levels(person, {"customers": "view", "godowns": "add"})
        self.assertEqual(count(), short)

    def test_a_person_given_access_can_sign_in_and_use_it(self):
        self.client.post(reverse("accounts:user_create"), new_user_data(roles=[], access_customers="change"))
        self.client.logout()
        self.assertTrue(can_sign_in("bilal", NEW_PASSWORD))
        person = User.objects.get(username="bilal")
        self.client.force_login(person)
        self.assertEqual(self.client.get(reverse("customers:customer_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("suppliers:supplier_list")).status_code, 403)
