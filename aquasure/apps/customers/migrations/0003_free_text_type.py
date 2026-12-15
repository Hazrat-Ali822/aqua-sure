"""The customer type becomes a name that can be typed: the old fixed keys are rewritten as their names.

Going back rewrites the usual names as the old keys and anything else as "other".
"""

from django.db import migrations, models

NAMES = {
    "household": "Household",
    "business": "Office or business",
    "retailer": "Retailer",
    "distributor": "Distributor",
    "walk_in": "Walk-in (unregistered)",
    "other": "Other",
}


def keys_to_names(apps, schema_editor):
    model = apps.get_model("customers", "customer")
    for key, name in NAMES.items():
        model.objects.filter(customer_type=key).update(customer_type=name)


def names_to_keys(apps, schema_editor):
    model = apps.get_model("customers", "customer")
    names_to_key = {name: key for key, name in NAMES.items()}
    for row in model.objects.exclude(customer_type__in=list(NAMES)).iterator():
        row.customer_type = names_to_key.get(row.customer_type, "other")
        row.save(update_fields=["customer_type"])


class Migration(migrations.Migration):
    dependencies = [("customers", "0002_customer_price_type")]

    operations = [
        migrations.RemoveConstraint(model_name="customer", name="customers_type_valid"),
        migrations.AlterField(
            model_name="customer",
            name="customer_type",
            field=models.CharField(default="Household", max_length=60),
        ),
        migrations.RunPython(keys_to_names, names_to_keys),
    ]
