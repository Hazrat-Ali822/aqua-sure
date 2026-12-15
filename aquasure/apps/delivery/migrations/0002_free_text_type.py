"""The vehicle type becomes a name that can be typed: the old fixed keys are rewritten as their names.

Going back rewrites the usual names as the old keys and anything else as "other".
"""

from django.db import migrations, models

NAMES = {
    "pickup": "Pickup",
    "van": "Van",
    "truck": "Truck",
    "loader_rickshaw": "Loader rickshaw",
    "motorcycle": "Motorcycle",
    "other": "Other",
}


def keys_to_names(apps, schema_editor):
    model = apps.get_model("delivery", "vehicle")
    for key, name in NAMES.items():
        model.objects.filter(vehicle_type=key).update(vehicle_type=name)


def names_to_keys(apps, schema_editor):
    model = apps.get_model("delivery", "vehicle")
    names_to_key = {name: key for key, name in NAMES.items()}
    for row in model.objects.exclude(vehicle_type__in=list(NAMES)).iterator():
        row.vehicle_type = names_to_key.get(row.vehicle_type, "other")
        row.save(update_fields=["vehicle_type"])


class Migration(migrations.Migration):
    dependencies = [("delivery", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="vehicle",
            name="vehicle_type",
            field=models.CharField(max_length=60),
        ),
        migrations.RunPython(keys_to_names, names_to_keys),
    ]
