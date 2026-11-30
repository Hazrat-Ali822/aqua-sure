"""Forbid overlapping price periods at the database level (PostgreSQL only).

Form and model validation already reject overlaps; this exclusion constraint also closes the
race where two people save overlapping prices at the same moment. ``btree_gist`` is a trusted
extension (PostgreSQL 13+), so the database owner can create it.
"""

from django.db import migrations

CREATE_SQL = """
CREATE EXTENSION IF NOT EXISTS btree_gist;
ALTER TABLE catalog_productprice ADD CONSTRAINT catalog_price_no_overlap EXCLUDE USING gist (
    product_variant_id WITH =,
    price_type WITH =,
    (COALESCE(customer_id, 0)) WITH =,
    daterange(effective_from, effective_to, '[]') WITH &&
);
"""

DROP_SQL = "ALTER TABLE catalog_productprice DROP CONSTRAINT IF EXISTS catalog_price_no_overlap;"


def add_constraint(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREATE_SQL)


def drop_constraint(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(DROP_SQL)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]

    operations = [migrations.RunPython(add_constraint, drop_constraint)]
