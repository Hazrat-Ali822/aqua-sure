from django.db import models, transaction


class TimeStampedModel(models.Model):
    """Creation and last-update times. Who changed what is recorded in the audit log."""

    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, editable=False)

    class Meta:
        abstract = True


class DocumentSequence(models.Model):
    """Gap-free document numbering (SRS BR-002). One row per prefix, locked while a number is taken."""

    prefix = models.CharField(max_length=10, unique=True)
    last_value = models.PositiveBigIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.prefix} at {self.last_value}"


def next_document_number(prefix: str) -> str:
    """Return the next number for ``prefix``, for example ``PO-000042``.

    Must run inside the caller's transaction: the row lock is held until it commits, so a
    rolled-back document gives its number back and numbers stay gap-free.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("next_document_number() must be called inside transaction.atomic().")
    sequence, _ = DocumentSequence.objects.select_for_update().get_or_create(prefix=prefix)
    sequence.last_value += 1
    sequence.save(update_fields=["last_value"])
    return f"{prefix}-{sequence.last_value:06d}"
