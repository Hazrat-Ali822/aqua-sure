import unittest
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.audit.models import AuditEvent
from apps.catalog.models import (
    PriceType,
    Product,
    ProductCategory,
    ProductPrice,
    ProductVariant,
    Unit,
    UnitConversion,
    UnitType,
)
from apps.catalog.services import get_effective_price
from apps.core.tests.helpers import formset_data, make_user, sync_roles
from apps.customers.models import Customer


class CatalogFixtures:
    @classmethod
    def setUpTestData(cls):
        sync_roles()
        cls.litre = Unit.objects.create(name="Litre", symbol="L", unit_type=UnitType.VOLUME, decimal_places=3)
        cls.ml = Unit.objects.create(name="Millilitre", symbol="ml", unit_type=UnitType.VOLUME)
        cls.kg = Unit.objects.create(name="Kilogram", symbol="kg", unit_type=UnitType.MASS, decimal_places=3)
        cls.product = Product.objects.create(product_code="WATER", name="AQUA SURE Water")
        cls.variant = ProductVariant.objects.create(
            product=cls.product, sku="AS-19L", capacity_value=Decimal("19"), capacity_unit=cls.litre
        )
        cls.customer = Customer.objects.create(customer_code="C-001", name="Test Office")


def product_post(code="AQUA-NEW", name="Test Product", variants=None):
    data = {"product_code": code, "name": name, "description": "", "active": "on"}
    rows = (
        variants
        if variants is not None
        else [
            {
                "sku": "tp-1-5l",
                "barcode": "",
                "capacity_value": "1.5",
                "capacity_unit": "",
                "packaging_type": "Bottle",
                "min_stock": "0",
                "active": "on",
            }
        ]
    )
    data.update(formset_data(rows))
    return data


class ProductViewTests(CatalogFixtures, TestCase):
    def setUp(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))

    def post_product(self, **kwargs):
        data = product_post(**kwargs)
        for key in list(data):
            if key.endswith("capacity_unit"):
                data[key] = str(self.litre.pk)
        return self.client.post(reverse("catalog:product_create"), data)

    def test_create_product_with_variant_normalises_codes_and_is_audited(self):
        response = self.post_product(code="aqua-new")
        self.assertRedirects(response, reverse("catalog:product_list"))
        product = Product.objects.get(product_code="AQUA-NEW")
        variant = product.variants.get()
        self.assertEqual(variant.sku, "TP-1-5L")
        self.assertIsNone(variant.barcode)
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_CREATED, object_type="catalog.product")
        self.assertEqual(event.details["items"], {"added": 1, "changed": 0, "removed": 0})

    def test_product_codes_are_unique_case_insensitively(self):
        response = self.post_product(code="water")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "already exists", status_code=400)

    def test_product_needs_at_least_one_variant(self):
        response = self.post_product(variants=[])
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Add at least one size", status_code=400)
        self.assertFalse(Product.objects.filter(product_code="AQUA-NEW").exists())

    def test_invalid_code_format_is_rejected(self):
        response = self.post_product(code="bad code!")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "letters, digits, or hyphens", status_code=400)

    def test_duplicate_sku_rolls_back_the_whole_product(self):
        response = self.post_product(
            variants=[
                {
                    "sku": "as-19l",
                    "capacity_value": "19",
                    "capacity_unit": "",
                    "packaging_type": "Bottle",
                    "min_stock": "0",
                    "active": "on",
                }
            ]
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Product.objects.filter(product_code="AQUA-NEW").exists())

    def test_update_records_changed_fields(self):
        data = {"product_code": "WATER", "name": "AQUA SURE Pure Water", "description": "", "active": "on"}
        data.update(
            formset_data(
                [
                    {
                        "id": str(self.variant.pk),
                        "sku": "AS-19L",
                        "capacity_value": "19",
                        "capacity_unit": str(self.litre.pk),
                        "packaging_type": "Bottle",
                        "min_stock": "0",
                        "active": "on",
                    },
                    # The blank extra row as a browser submits it: defaults only.
                    {"packaging_type": "Bottle", "min_stock": "0", "active": "on"},
                ],
                initial=1,
            )
        )
        response = self.client.post(reverse("catalog:product_update", args=[self.product.pk]), data)
        self.assertRedirects(response, reverse("catalog:product_list"))
        event = AuditEvent.objects.get(action=AuditEvent.Action.RECORD_UPDATED)
        self.assertEqual(event.details["changes"], {"name": ["AQUA SURE Water", "AQUA SURE Pure Water"]})

    def test_list_searches_by_sku_without_duplicates(self):
        ProductVariant.objects.create(
            product=self.product, sku="AS-19L-B", capacity_value=Decimal("19"), capacity_unit=self.litre
        )
        response = self.client.get(reverse("catalog:product_list"), {"q": "as-19"})
        self.assertEqual(len(response.context["rows"]), 1)
        self.assertEqual(len(response.context["object_list"][0].sizes_now), 2)

    def test_list_shows_each_size_with_todays_retail_rate(self):
        ProductPrice.objects.create(
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("250"),
            effective_from=timezone.localdate() - timedelta(days=5),
        )
        ProductPrice.objects.create(  # a rate that ended yesterday is not today's
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("999"),
            effective_from=timezone.localdate() - timedelta(days=30),
            effective_to=timezone.localdate() - timedelta(days=6),
        )
        ProductVariant.objects.create(
            product=self.product, sku="AS-1L", capacity_value=Decimal("1"), capacity_unit=self.litre
        )
        page = self.client.get(reverse("catalog:product_list"))
        self.assertContains(page, "Sizes and retail rate")
        self.assertContains(page, "1 L: no rate yet, 19 L: PKR 250.00")
        self.assertNotContains(page, "Sizes in use")

    def test_the_four_setup_links_sit_under_one_more_button(self):
        page = self.client.get(reverse("catalog:product_list"))
        self.assertContains(page, "<summary", msg_prefix="More button")
        for label in ("Categories", "Units", "Convert units", "Returnable bottles"):
            self.assertContains(page, f">{label}</a>")
        self.assertNotContains(page, "Unit conversions")
        self.assertNotContains(page, "Container types")
        conversions = self.client.get(reverse("catalog:conversion_list"))
        self.assertContains(conversions, "<h1>Convert units</h1>")
        self.assertContains(conversions, "New conversion")
        self.assertContains(conversions, "No conversions yet.")
        self.assertNotContains(conversions, "No convert units")
        self.assertNotContains(conversions, "Only one direction")
        self.assertContains(
            self.client.get(reverse("catalog:container_type_list")), "<h1>Returnable bottles</h1>"
        )


class UnitConversionTests(CatalogFixtures, TestCase):
    def test_incompatible_unit_types_are_rejected(self):
        conversion = UnitConversion(from_unit=self.litre, to_unit=self.kg, factor=Decimal("1"))
        with self.assertRaises(ValidationError):
            conversion.full_clean()

    def test_reverse_duplicate_is_rejected(self):
        UnitConversion.objects.create(from_unit=self.litre, to_unit=self.ml, factor=Decimal("1000"))
        reverse_conversion = UnitConversion(from_unit=self.ml, to_unit=self.litre, factor=Decimal("0.001"))
        with self.assertRaisesMessage(ValidationError, "reverse conversion already exists"):
            reverse_conversion.full_clean()

    def test_database_rejects_zero_factor_and_same_unit(self):
        for kwargs in (
            {"to_unit": self.ml, "factor": Decimal("0")},
            {"to_unit": self.litre, "factor": Decimal("1")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(IntegrityError), transaction.atomic():
                UnitConversion.objects.create(from_unit=self.litre, **kwargs)

    def test_readable_label(self):
        conversion = UnitConversion.objects.create(
            from_unit=self.litre, to_unit=self.ml, factor=Decimal("1000")
        )
        self.assertEqual(str(conversion), "1 L = 1000 ml")


class CategoryTests(TestCase):
    def test_category_cannot_be_nested_inside_its_descendant(self):
        parent = ProductCategory.objects.create(name="Water")
        child = ProductCategory.objects.create(name="Bottled", parent=parent)
        parent.parent = child
        with self.assertRaisesMessage(ValidationError, "cannot be placed inside itself"):
            parent.full_clean()


class PriceRuleTests(CatalogFixtures, TestCase):
    def price(self, start, end=None, amount="250.00", price_type=PriceType.RETAIL, customer=None):
        return ProductPrice(
            product_variant=self.variant,
            price_type=price_type,
            customer=customer,
            unit_price=Decimal(amount),
            effective_from=start,
            effective_to=end,
        )

    def test_overlapping_periods_are_rejected(self):
        self.price(date(2026, 1, 1), date(2026, 6, 30)).save()
        for start, end in (
            (date(2026, 6, 30), None),
            (date(2025, 12, 1), date(2026, 1, 1)),
            (date(2026, 3, 1), None),
        ):
            with self.subTest(start=start, end=end), self.assertRaisesMessage(ValidationError, "overlaps"):
                self.price(start, end).full_clean()

    def test_adjacent_periods_and_other_scopes_are_allowed(self):
        self.price(date(2026, 1, 1), date(2026, 6, 30)).save()
        self.price(date(2026, 7, 1)).full_clean()
        self.price(date(2026, 1, 1), price_type=PriceType.WHOLESALE).full_clean()
        self.price(date(2026, 1, 1), price_type=PriceType.CUSTOMER, customer=self.customer).full_clean()

    def test_open_ended_price_blocks_later_price_until_ended(self):
        self.price(date(2026, 1, 1)).save()
        with self.assertRaises(ValidationError):
            self.price(date(2027, 1, 1)).full_clean()

    def test_customer_scope_rules(self):
        with self.assertRaisesMessage(ValidationError, "Choose the customer"):
            self.price(date(2026, 1, 1), price_type=PriceType.CUSTOMER).full_clean()
        with self.assertRaisesMessage(ValidationError, "Only customer-specific prices"):
            self.price(date(2026, 1, 1), customer=self.customer).full_clean()

    def test_end_before_start_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, "cannot be before the start date"):
            self.price(date(2026, 2, 1), date(2026, 1, 1)).full_clean()

    def test_database_rejects_invalid_prices_that_skip_validation(self):
        invalid = (
            {"unit_price": Decimal("0")},
            {"effective_to": date(2025, 1, 1)},
            {"price_type": PriceType.CUSTOMER},
        )
        for overrides in invalid:
            values = {
                "product_variant": self.variant,
                "price_type": PriceType.RETAIL,
                "unit_price": Decimal("10"),
                "effective_from": date(2026, 1, 1),
                **overrides,
            }
            with self.subTest(overrides=overrides), self.assertRaises(IntegrityError), transaction.atomic():
                ProductPrice.objects.create(**values)

    @unittest.skipUnless(connection.vendor == "postgresql", "exclusion constraint exists on PostgreSQL only")
    def test_database_rejects_overlapping_prices_that_skip_validation(self):
        self.price(date(2026, 1, 1)).save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.price(date(2026, 5, 1)).save()

    @unittest.skipUnless(connection.vendor == "postgresql", "exclusion constraint exists on PostgreSQL only")
    def test_database_rejects_an_edit_that_makes_prices_overlap(self):
        self.price(date(2026, 1, 1), date(2026, 6, 30)).save()
        later = self.price(date(2026, 7, 1))
        later.save()
        later.save()  # saving a row again is not an overlap with itself
        later.effective_from = date(2026, 6, 30)
        with self.assertRaises(IntegrityError), transaction.atomic():
            later.save()


class EffectivePriceTests(CatalogFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        common = {"product_variant": cls.variant}
        cls.old = ProductPrice.objects.create(
            **common,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("200"),
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 6, 30),
        )
        cls.new = ProductPrice.objects.create(
            **common, price_type=PriceType.RETAIL, unit_price=Decimal("220"), effective_from=date(2026, 7, 1)
        )
        cls.special = ProductPrice.objects.create(
            **common,
            price_type=PriceType.CUSTOMER,
            customer=cls.customer,
            unit_price=Decimal("190"),
            effective_from=date(2026, 3, 1),
            effective_to=date(2026, 3, 31),
        )

    def lookup(self, on_date, customer=None):
        return get_effective_price(
            self.variant, on_date=on_date, price_type=PriceType.RETAIL, customer=customer
        )

    def test_price_follows_the_date(self):
        self.assertEqual(self.lookup(date(2026, 6, 30)), self.old)
        self.assertEqual(self.lookup(date(2026, 7, 1)), self.new)
        self.assertIsNone(self.lookup(date(2025, 12, 31)))

    def test_customer_specific_price_wins_only_inside_its_period(self):
        self.assertEqual(self.lookup(date(2026, 3, 15), customer=self.customer), self.special)
        self.assertEqual(self.lookup(date(2026, 4, 1), customer=self.customer), self.old)

    def test_customer_type_is_not_a_general_price_type(self):
        with self.assertRaises(ValueError):
            get_effective_price(self.variant, on_date=date(2026, 3, 1), price_type=PriceType.CUSTOMER)


class PriceViewTests(CatalogFixtures, TestCase):
    def setUp(self):
        self.client.force_login(make_user("owner", roles.OWNER_ADMIN))
        self.today = timezone.localdate()

    def price_post(self, **overrides):
        data = {
            "product_variant": str(self.variant.pk),
            "price_type": PriceType.RETAIL,
            "customer": "",
            "unit_price": "250.00",
            "effective_from": self.today.isoformat(),
            "effective_to": "",
        }
        data.update(overrides)
        return data

    def test_create_price_and_reject_overlap(self):
        response = self.client.post(reverse("catalog:price_create"), self.price_post())
        self.assertRedirects(response, reverse("catalog:price_list"))
        response = self.client.post(
            reverse("catalog:price_create"),
            self.price_post(effective_from=(self.today + timedelta(days=30)).isoformat()),
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "End the existing price first", status_code=400)
        self.assertEqual(ProductPrice.objects.count(), 1)

    def test_started_price_only_allows_ending_it(self):
        price = ProductPrice.objects.create(
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("250"),
            effective_from=self.today - timedelta(days=10),
        )
        url = reverse("catalog:price_update", args=[price.pk])
        self.assertContains(self.client.get(url), "only its end date can change")

        yesterday = (self.today - timedelta(days=1)).isoformat()
        response = self.client.post(url, self.price_post(unit_price="1.00", effective_to=yesterday))
        self.assertRedirects(response, reverse("catalog:price_list"))
        price.refresh_from_db()
        self.assertEqual(price.unit_price, Decimal("250.00"))
        self.assertEqual(price.effective_to.isoformat(), yesterday)

    def test_started_price_cannot_be_ended_further_back_than_yesterday(self):
        price = ProductPrice.objects.create(
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("250"),
            effective_from=self.today - timedelta(days=30),
        )
        response = self.client.post(
            reverse("catalog:price_update", args=[price.pk]),
            self.price_post(effective_to=(self.today - timedelta(days=5)).isoformat()),
        )
        self.assertEqual(response.status_code, 400)
        price.refresh_from_db()
        self.assertIsNone(price.effective_to)

    def test_scheduled_price_can_still_be_corrected(self):
        price = ProductPrice.objects.create(
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("250"),
            effective_from=self.today + timedelta(days=7),
        )
        response = self.client.post(
            reverse("catalog:price_update", args=[price.pk]),
            self.price_post(unit_price="260.00", effective_from=price.effective_from.isoformat()),
        )
        self.assertRedirects(response, reverse("catalog:price_list"))
        price.refresh_from_db()
        self.assertEqual(price.unit_price, Decimal("260.00"))

    def test_period_filter(self):
        ProductPrice.objects.create(
            product_variant=self.variant,
            price_type=PriceType.RETAIL,
            unit_price=Decimal("250"),
            effective_from=self.today + timedelta(days=7),
        )
        response = self.client.get(reverse("catalog:price_list"))
        self.assertEqual(len(response.context["rows"]), 0)
        response = self.client.get(reverse("catalog:price_list"), {"period": "scheduled"})
        self.assertEqual(response.context["rows"][0]["cells"][-1], "Scheduled")
