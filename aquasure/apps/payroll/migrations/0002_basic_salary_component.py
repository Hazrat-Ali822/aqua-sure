"""Seed the basic salary component. Payroll treats the component with code BASIC as basic salary."""

from django.db import migrations


def seed(apps, schema_editor):
    SalaryComponent = apps.get_model("payroll", "SalaryComponent")
    SalaryComponent.objects.get_or_create(
        code="BASIC", defaults={"name": "Basic salary", "component_type": "earning"}
    )


class Migration(migrations.Migration):
    dependencies = [("payroll", "0001_initial")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
