"""PostgreSQL triggers that make posted tables append-only (SRS BR-003, FR-027, AT-10).

The models already refuse updates and deletes; the trigger also covers raw SQL and any other
code path. TRUNCATE is not blocked so test-database teardown and controlled maintenance work.
"""

from django.db import migrations

FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION aquasure_block_posted_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only (% blocked)', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def append_only(*tables: str) -> migrations.RunPython:
    def forwards(apps, schema_editor):
        if schema_editor.connection.vendor != "postgresql":
            return
        # params=None: the SQL contains literal % signs, which must not be read as placeholders.
        schema_editor.execute(FUNCTION_SQL, params=None)
        for table in tables:
            schema_editor.execute(
                f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION aquasure_block_posted_change();"
            )

    def backwards(apps, schema_editor):
        if schema_editor.connection.vendor != "postgresql":
            return
        for table in tables:
            schema_editor.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table};")

    return migrations.RunPython(forwards, backwards)
