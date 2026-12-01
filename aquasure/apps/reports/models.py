"""Report permissions (SRS section 9). Reports read other apps' records and store nothing."""

from django.db import models


class ReportAccess(models.Model):
    """Holds one permission per report group; it has no table."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ("view_sales_report", "Can view sales and gross margin reports"),
            ("view_receivables_report", "Can view customer receivables ageing"),
            ("view_payables_report", "Can view supplier payables ageing"),
            ("view_route_report", "Can view route settlement and vehicle stock reports"),
            ("view_production_report", "Can view production reports"),
            ("view_stock_report", "Can view stock movement reports"),
            ("view_expense_report", "Can view expense reports"),
            ("view_payroll_report", "Can view employee cost reports"),
        ]

    def __str__(self) -> str:
        return "Report access"
