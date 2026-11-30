"""Employee master (ERD 4.2). Salary data arrives with payroll (Sprint 5), behind its own permissions."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.fields import CodeField
from apps.core.models import TimeStampedModel
from apps.core.validators import phone_validator


class EmploymentStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_LEAVE = "on_leave", "On leave"
    RESIGNED = "resigned", "Resigned"
    TERMINATED = "terminated", "Terminated"


# Statuses of people who can be assigned work (routes, custody, customers).
WORKING_STATUSES = (EmploymentStatus.ACTIVE, EmploymentStatus.ON_LEAVE)


class Employee(TimeStampedModel):
    employee_code = CodeField()
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="employee",
        help_text="The sign-in account this employee uses, if any.",
    )
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)
    designation = models.CharField(
        max_length=80, blank=True, help_text="For example Salesman, Driver, Storekeeper."
    )
    department = models.CharField(max_length=80, blank=True)
    joining_date = models.DateField(null=True, blank=True)
    employment_status = models.CharField(
        max_length=20, choices=EmploymentStatus.choices, default=EmploymentStatus.ACTIVE, db_index=True
    )

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(employment_status__in=EmploymentStatus.values), name="employees_status_valid"
            )
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.employee_code})"

    @property
    def is_working(self) -> bool:
        return self.employment_status in WORKING_STATUSES
