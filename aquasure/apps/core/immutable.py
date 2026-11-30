"""Append-only records: posted documents are never edited or deleted (SRS BR-003, FR-027)."""

from django.db import models


class ImmutableRecordError(Exception):
    """Raised when code tries to change or remove a posted record."""


class ImmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError(
            f"{self.model._meta.verbose_name_plural} are posted records and cannot be updated."
        )

    def delete(self):
        raise ImmutableRecordError(
            f"{self.model._meta.verbose_name_plural} are posted records and cannot be deleted."
        )


class ImmutableModel(models.Model):
    """Rows can be inserted once; later saves and deletes raise ``ImmutableRecordError``."""

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError(f"This {self._meta.verbose_name} is posted and cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError(f"This {self._meta.verbose_name} is posted and cannot be deleted.")
