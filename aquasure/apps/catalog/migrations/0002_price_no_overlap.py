"""Forbid overlapping price periods at the database level (PostgreSQL only).

Form and model validation already reject overlaps; this exclusion constraint also closes the
race where two people save overlapping prices at the same moment. ``btree_gist`` is a trusted
extension (PostgreSQL 13+), so the database owner can create it. Some shared hosts do not install
it; there a trigger enforces the same rule and fails with the same error.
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

# The advisory lock makes two saves for one product, price type and customer take turns, so the
# second one sees the first. params=None is used below, as for any SQL run as written.
TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION catalog_price_no_overlap_check() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(
        'catalog_productprice:' || NEW.product_variant_id || ':' || NEW.price_type || ':'
        || COALESCE(NEW.customer_id, 0)
    ));
    IF EXISTS (
        SELECT 1 FROM catalog_productprice
        WHERE id <> NEW.id
          AND product_variant_id = NEW.product_variant_id
          AND price_type = NEW.price_type
          AND COALESCE(customer_id, 0) = COALESCE(NEW.customer_id, 0)
          AND daterange(effective_from, effective_to, '[]')
              && daterange(NEW.effective_from, NEW.effective_to, '[]')
    ) THEN
        RAISE EXCEPTION 'price periods overlap'
            USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'catalog_price_no_overlap';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER catalog_price_no_overlap BEFORE INSERT OR UPDATE ON catalog_productprice
    FOR EACH ROW EXECUTE FUNCTION catalog_price_no_overlap_check();
"""

DROP_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS catalog_price_no_overlap ON catalog_productprice;
DROP FUNCTION IF EXISTS catalog_price_no_overlap_check();
"""

DROP_SQL = "ALTER TABLE catalog_productprice DROP CONSTRAINT IF EXISTS catalog_price_no_overlap;"


def has_btree_gist(connection) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'btree_gist'")
        return cursor.fetchone() is not None


def add_constraint(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    if has_btree_gist(schema_editor.connection):
        schema_editor.execute(CREATE_SQL)
    else:
        schema_editor.execute(TRIGGER_SQL, params=None)


def drop_constraint(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(DROP_SQL)
        schema_editor.execute(DROP_TRIGGER_SQL, params=None)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]

    operations = [migrations.RunPython(add_constraint, drop_constraint)]
