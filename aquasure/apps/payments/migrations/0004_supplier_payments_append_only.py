from django.db import migrations

from apps.core.migration_helpers import append_only


class Migration(migrations.Migration):
    dependencies = [("payments", "0003_supplier_payments")]

    operations = [append_only("payments_supplierpayment")]
