#!/usr/bin/env bash
# Restore drill: restore the latest backup into a scratch database and prove the books reconcile.
# Run monthly and before go-live. Needs a PostgreSQL role allowed to create databases.
# Usage: deploy/restore-drill.sh [path/to/backup.dump]
set -euo pipefail

APP_DIR=/srv/aquasure/aquasure
BACKUP_DIR=${BACKUP_DIR:-/var/backups/aquasure}
SCRATCH_DB=${SCRATCH_DB:-aquasure_restore_drill}

dump=${1:-$(ls -1t "$BACKUP_DIR"/aquasure-*.dump | head -n 1)}
DATABASE_URL=$(grep -E '^DATABASE_URL=' "$APP_DIR/.env" | cut -d= -f2-)
# Same server and role, scratch database name. DATABASE_URL must end with the database name
# (no ?query parameters), for example postgres://aquasure:secret@localhost:5432/aquasure.
SCRATCH_URL="${DATABASE_URL%/*}/$SCRATCH_DB"

echo "Restoring $dump into $SCRATCH_DB"
dropdb --if-exists --maintenance-db="$DATABASE_URL" "$SCRATCH_DB"
createdb --maintenance-db="$DATABASE_URL" "$SCRATCH_DB"
pg_restore --no-owner --exit-on-error --dbname="$SCRATCH_URL" "$dump"

cd "$APP_DIR"
export DJANGO_SETTINGS_MODULE=config.settings.production
DATABASE_URL="$SCRATCH_URL" /srv/aquasure/.venv/bin/python manage.py migrate --check
DATABASE_URL="$SCRATCH_URL" /srv/aquasure/.venv/bin/python manage.py check_ledger
DATABASE_URL="$SCRATCH_URL" /srv/aquasure/.venv/bin/python manage.py shell -c "
from apps.accounting.models import JournalEntry
from apps.sales.models import SalesInvoice
from apps.payroll.models import Payroll
print('journal entries', JournalEntry.objects.count())
print('invoices', SalesInvoice.objects.count())
print('payrolls', Payroll.objects.count())
"

dropdb --maintenance-db="$DATABASE_URL" "$SCRATCH_DB"
echo "Restore drill passed for $dump"
