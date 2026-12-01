"""A lock-free PostgreSQL sequence for journal numbers (see services.next_entry_number)."""

from django.db import migrations


def create_sequence(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    DocumentSequence = apps.get_model("core", "DocumentSequence")
    used = DocumentSequence.objects.filter(prefix="JE").values_list("last_value", flat=True).first() or 0
    schema_editor.execute(f"CREATE SEQUENCE IF NOT EXISTS accounting_journal_number_seq START {int(used) + 1}")


def drop_sequence(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("DROP SEQUENCE IF EXISTS accounting_journal_number_seq")


class Migration(migrations.Migration):
    dependencies = [("accounting", "0003_seed_chart_of_accounts"), ("core", "0001_initial")]

    operations = [migrations.RunPython(create_sequence, drop_sequence)]
