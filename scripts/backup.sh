#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUTPUT="$BACKUP_DIR/starino-$TIMESTAMP.sql.gz"

# DATABASE_URL is expected to be a PostgreSQL URL for production backups.
pg_dump "$DATABASE_URL" | gzip > "$OUTPUT"
echo "Backup written to $OUTPUT"
find "$BACKUP_DIR" -type f -name 'starino-*.sql.gz' -mtime +14 -delete
