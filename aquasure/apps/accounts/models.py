from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Application user. A custom model from the first migration keeps later changes cheap (SRS FR-001).

    Users with history are deactivated (``is_active = False``), never deleted: audit records
    reference them with a protected foreign key.
    """

    class Meta:
        ordering = ["username"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="accounts_user_email_ci_unique",
                violation_error_message="Another user already has this email address.",
            ),
        ]
