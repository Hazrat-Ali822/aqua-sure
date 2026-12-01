#!/usr/bin/env bash
# Daily PostgreSQL backup for AQUA SURE (SRS section 8: backup and recovery).
# Run as the aquasure user from cron, for example: 15 2 * * * /srv/aquasure/aquasure/deploy/backup.sh
# Keeps 30 days of dumps. Copy the backup folder off the server too (another machine or storage).
set -euo pipefail

APP_DIR=/srv/aquasure/aquasure
BACKUP_DIR=${BACKUP_DIR:-/var/backups/aquasure}
KEEP_DAYS=${KEEP_DAYS:-30}

DATABASE_URL=$(grep -E '^DATABASE_URL=' "$APP_DIR/.env" | cut -d= -f2-)
if [[ -z "$DATABASE_URL" ]]; then
    echo "DATABASE_URL is not set in $APP_DIR/.env" >&2
    exit 1
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
target="$BACKUP_DIR/aquasure-$(date +%Y%m%d-%H%M).dump"
pg_dump --format=custom --no-owner --file="$target.partial" "$DATABASE_URL"
mv "$target.partial" "$target"
chmod 600 "$target"
find "$BACKUP_DIR" -name 'aquasure-*.dump' -mtime +"$KEEP_DAYS" -delete
echo "Backup written: $target"
