from django.db import migrations

from apps.core.migration_helpers import append_only


class Migration(migrations.Migration):
    dependencies = [("sales", "0001_initial")]

    operations = [append_only("sales_salesinvoiceitem", "sales_salesreturnitem")]
