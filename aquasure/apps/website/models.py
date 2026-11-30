from django.db import models


class EnquiryType(models.TextChoices):
    HOME = "home", "Home delivery"
    OFFICE = "office", "Office or business supply"
    EVENT = "event", "Event or bulk order"
    PARTNER = "partner", "Distribution partnership"
    OTHER = "other", "Something else"


class EnquiryStatus(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    CLOSED = "closed", "Closed"


class Enquiry(models.Model):
    """A message sent through the public contact form; a sales lead for the team to follow up."""

    Type = EnquiryType
    Status = EnquiryStatus

    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    area = models.CharField("area or city", max_length=120, blank=True)
    enquiry_type = models.CharField(max_length=20, choices=EnquiryType.choices, default=EnquiryType.HOME)
    message = models.TextField(max_length=2000, blank=True)
    status = models.CharField(
        max_length=20, choices=EnquiryStatus.choices, default=EnquiryStatus.NEW, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "enquiries"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=EnquiryStatus.values),
                name="website_enquiry_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(enquiry_type__in=EnquiryType.values),
                name="website_enquiry_type_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_enquiry_type_display()})"
