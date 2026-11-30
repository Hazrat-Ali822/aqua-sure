from django.db import models


class TimeStampedModel(models.Model):
    """Creation and last-update times. Who changed what is recorded in the audit log."""

    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, editable=False)

    class Meta:
        abstract = True
