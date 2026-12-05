"""Why fewer bottles were made, and the material-use check on completion."""

import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts import roles
from apps.audit.models import AuditEvent
from apps.core.tests.helpers import make_user, sync_roles
from apps.production.models import BatchStatus, ProductionBatch
from apps.production.services import ProductionError, complete_batch, plan_batch

from .test_production_to_stock import DAY, ProductionFixtures

D = Decimal
CHECK_NUMBERS = "Check the numbers: 100 bottles usually need about 100 pc of"


class CompletionShortfallTests(ProductionFixtures, TestCase):
    def setUp(self):
        self.make_recipe()
        sync_roles()
        self.client.force_login(make_user("boss", roles.OWNER_ADMIN))

    def plan(self, qty="200"):
        return plan_batch(
            product_variant=self.bottle,
            warehouse=self.main,
            production_date=DAY,
            planned_qty=D(qty),
            user=self.user,
        )

    def post(self, batch, *, made="100", good=None, bad="0", cap=None, label=None, key=None, **extra):
        data = {
            "actual_qty": made,
            "accepted_qty": good if good is not None else made,
            "rejected_qty": bad,
            "completion_key": str(key or uuid.uuid4()),
            f"used_{self.cap.pk}": cap if cap is not None else made,
            f"used_{self.label.pk}": label if label is not None else str(D(made) * D("1.02")),
        }
        data.update(extra)
        return self.client.post(reverse("production:batch_complete", args=[batch.pk]), data)

    # Why fewer?

    def test_fewer_without_a_reason_is_refused(self):
        batch = self.plan()
        response = self.post(batch)
        self.assertContains(response, "Choose why fewer bottles were made.", status_code=400)
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)

    def test_other_needs_a_note(self):
        batch = self.plan()
        response = self.post(batch, shortfall_reason="other")
        self.assertContains(response, "Write a short note for Other.", status_code=400)

    def test_reason_and_note_are_saved_and_shown(self):
        batch = self.plan()
        response = self.post(batch, shortfall_reason="power_cut", shortfall_note="Generator failed")
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual((batch.shortfall_reason, batch.shortfall_note), ("power_cut", "Generator failed"))
        detail = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(detail, "Why fewer?")
        self.assertContains(detail, "Power cut")
        self.assertContains(detail, "Generator failed")

    def test_completed_batch_page_uses_plain_words_and_pkr(self):
        batch = self.plan()
        self.post(batch, shortfall_reason="power_cut")
        detail = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(detail, '<th scope="col" class="num">Cost each</th>')
        self.assertNotRegex(detail.content.decode(), r'<td class="num">\d+\.\d\d</td>')
        self.assertContains(detail, "Cost each is rounded to 2 decimals; the total uses the exact cost.")

    def test_completion_form_says_should_use(self):
        batch = self.plan()
        page = self.client.get(reverse("production:batch_complete", args=[batch.pk]))
        self.assertContains(page, '<th scope="col" class="num">Should use</th>')
        self.assertNotContains(page, ">Planned<")

    def test_closed_plan_message_is_plain(self):
        batch = self.plan()
        self.post(batch, shortfall_reason="power_cut")
        response = self.client.get(reverse("production:batch_complete", args=[batch.pk]), follow=True)
        self.assertContains(response, f"The bottles for plan {batch.batch_number} are already saved")
        self.assertNotContains(response, "is not open for completion")

    def test_cancel_message_is_plain(self):
        batch = self.plan()
        detail = self.client.get(reverse("production:batch_detail", args=[batch.pk]))
        self.assertContains(detail, "Cancel plan")
        self.assertNotContains(detail, "Cancel batch")
        response = self.client.post(
            reverse("production:batch_cancel", args=[batch.pk]), {"reason": "Order changed"}, follow=True
        )
        self.assertContains(response, f"Plan {batch.batch_number} cancelled.")

    def test_service_refuses_a_note_longer_than_255_characters(self):
        batch = self.plan()
        with self.assertRaisesMessage(ProductionError, "Keep the note under 255 characters."):
            complete_batch(
                batch,
                actual_qty=D("100"),
                accepted_qty=D("100"),
                rejected_qty=D("0"),
                consumption={self.cap.pk: D("100"), self.label.pk: D("102")},
                checks=[],
                user=self.user,
                completion_key=uuid.uuid4(),
                shortfall_reason="other",
                shortfall_note="x" * 256,
            )

    def test_full_output_ignores_the_reason(self):
        batch = self.plan("100")
        response = self.post(batch, shortfall_reason="power_cut", shortfall_note="Ignored")
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual((batch.shortfall_reason, batch.shortfall_note), ("", ""))

    def test_resubmitting_the_same_key_keeps_the_first_reason(self):
        batch = self.plan()
        key = uuid.uuid4()
        self.post(batch, shortfall_reason="power_cut", key=key)
        self.post(batch, shortfall_reason="machine_breakdown", key=key)
        batch.refresh_from_db()
        self.assertEqual(batch.shortfall_reason, "power_cut")

    def test_audit_event_includes_reason_and_note(self):
        batch = self.plan()
        self.post(batch, shortfall_reason="bad_material", shortfall_note="Leaky caps")
        event = AuditEvent.objects.filter(object_id=str(batch.pk), action=AuditEvent.Action.RECORD_POSTED)
        details = event.latest("id").details
        self.assertEqual(details["shortfall_reason"], "bad_material")
        self.assertEqual(details["shortfall_note"], "Leaky caps")

    def test_service_blanks_reason_when_not_short_and_rejects_unknown_reason(self):
        batch = self.plan("100")
        done = complete_batch(
            batch,
            actual_qty=D("100"),
            accepted_qty=D("100"),
            rejected_qty=D("0"),
            consumption={self.cap.pk: D("100"), self.label.pk: D("102")},
            checks=[],
            user=self.user,
            completion_key=uuid.uuid4(),
            shortfall_reason="power_cut",
            shortfall_note="x",
        )
        self.assertEqual((done.shortfall_reason, done.shortfall_note), ("", ""))
        other = self.plan("100")
        with self.assertRaises(ProductionError):
            complete_batch(
                other,
                actual_qty=D("50"),
                accepted_qty=D("50"),
                rejected_qty=D("0"),
                consumption={self.cap.pk: D("50")},
                checks=[],
                user=self.user,
                completion_key=uuid.uuid4(),
                shortfall_reason="made-up",
            )

    # Material check

    def test_low_material_use_needs_confirmation_and_posts_nothing(self):
        batch = self.plan()
        response = self.post(batch, shortfall_reason="power_cut", cap="50")
        self.assertContains(response, CHECK_NUMBERS)
        self.assertContains(response, "but 50 was entered.")
        self.assertContains(response, "These numbers are correct")
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.PLANNED)
        self.assertEqual(ProductionBatch.objects.get().material_cost, None)

    def test_confirmed_numbers_are_posted(self):
        batch = self.plan()
        response = self.post(batch, shortfall_reason="power_cut", cap="50", numbers_confirmed="on")
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, BatchStatus.COMPLETED)

    def test_high_material_use_warns(self):
        batch = self.plan("100")
        response = self.post(batch, cap="121")
        self.assertContains(response, "Check the numbers: 100 bottles usually need about 100")

    def test_use_within_90_to_120_percent_has_no_warning(self):
        for cap in ("90", "120"):
            batch = self.plan("100")
            response = self.post(batch, cap=cap)
            self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))

    def test_tick_box_is_hidden_until_a_warning_shows(self):
        batch = self.plan()
        page = self.client.get(reverse("production:batch_complete", args=[batch.pk]))
        self.assertNotContains(page, "These numbers are correct")
        self.assertContains(page, "Why fewer?")

    def test_expected_use_scales_with_bottles_made(self):
        # Planned 200 bottles needs 200 caps; 100 made needs about 100, so 100 caps is fine.
        batch = self.plan()
        response = self.post(batch, shortfall_reason="power_cut", cap="100")
        self.assertRedirects(response, reverse("production:batch_detail", args=[batch.pk]))
