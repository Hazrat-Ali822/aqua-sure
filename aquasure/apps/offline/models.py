from django.conf import settings
from django.db import models


class OfflineEntry(models.Model):
    """An entry made on a device without a connection that the server has accepted.

    The device gives each entry an id before it is sent. The server keeps the id of every entry it
    accepted, so a send that is repeated (a dropped connection, a second tab, a double tap) posts
    once and gets the first answer again. An entry the server refused leaves no row: it can be sent
    again later (for example once the stock has arrived) and will not count as a repeat.
    See docs/offline-design.md.
    """

    entry_id = models.UUIDField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="offline_entries"
    )
    path = models.CharField(max_length=255)
    # The device's clock when the entry was made; for information, never used for posting.
    made_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    message = models.CharField(max_length=500, blank=True)
    location = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "entry_id"], name="offline_entry_once_per_user"),
        ]
        ordering = ["-received_at"]

    def __str__(self) -> str:
        return f"{self.entry_id} ({self.path})"
