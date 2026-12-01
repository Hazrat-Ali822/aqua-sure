from django.db import migrations

from apps.core.migration_helpers import append_only


class Migration(migrations.Migration):
    dependencies = [("accounting", "0001_initial")]

    operations = [append_only("accounting_journalentry", "accounting_journalline")]
