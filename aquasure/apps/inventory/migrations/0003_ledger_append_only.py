from django.db import migrations

from apps.core.migration_helpers import append_only


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_stockmovement_stockmovementline_stockbalance_and_more")]

    operations = [append_only("inventory_stockmovement", "inventory_stockmovementline")]
