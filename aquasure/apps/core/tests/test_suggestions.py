"""The values a text box offers: the ones already saved, most used first."""

from django.test import TestCase

from apps.core.suggestions import most_used, suggest_from
from apps.suppliers.models import Supplier


class MostUsedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for number, address in enumerate(["B Road", "A Road", "B Road", "", "C Road", "B Road", "A Road"]):
            Supplier.objects.create(supplier_code=f"S-{number}", name=f"S{number}", address=address)

    def test_most_used_first_then_by_name_and_never_blank(self):
        self.assertEqual(most_used(Supplier.objects.all(), "address"), ["B Road", "A Road", "C Road"])

    def test_only_the_rows_of_the_queryset_count(self):
        self.assertEqual(
            most_used(Supplier.objects.filter(supplier_code__in=["S-1", "S-4"]), "address"),
            ["A Road", "C Road"],
        )

    def test_the_number_offered_is_capped(self):
        self.assertEqual(most_used(Supplier.objects.all(), "address", limit=2), ["B Road", "A Road"])

    def test_a_box_is_tied_to_its_list_and_the_browser_history_is_left_out(self):
        class Box:
            class widget:  # stands in for a form widget
                attrs = {}

        suggest_from(Box, "some-list")
        self.assertEqual(Box.widget.attrs, {"list": "some-list", "autocomplete": "off"})
