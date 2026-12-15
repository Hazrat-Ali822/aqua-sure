"""The packaging type of a size becomes a name that can be typed: the old fixed keys are rewritten as their names.

Going back rewrites the usual names as the old keys and anything else as "other".
"""

from django.db import migrations, models

NAMES = {
    "bottle": "Bottle",
    "dispenser_bottle": "Dispenser bottle",
    "jug": "Jug with handle",
    "carton": "Carton or pack",
    "other": "Other",
}


def keys_to_names(apps, schema_editor):
    model = apps.get_model("catalog", "productvariant")
    for key, name in NAMES.items():
        model.objects.filter(packaging_type=key).update(packaging_type=name)


def names_to_keys(apps, schema_editor):
    model = apps.get_model("catalog", "productvariant")
    names_to_key = {name: key for key, name in NAMES.items()}
    for row in model.objects.exclude(packaging_type__in=list(NAMES)).iterator():
        row.packaging_type = names_to_key.get(row.packaging_type, "other")
        row.save(update_fields=["packaging_type"])


class Migration(migrations.Migration):
    dependencies = [("catalog", "0003_container_types")]

    operations = [
        migrations.AlterField(
            model_name="productvariant",
            name="packaging_type",
            field=models.CharField(default="Bottle", max_length=60),
        ),
        migrations.RunPython(keys_to_names, names_to_keys),
    ]
