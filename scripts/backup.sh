#!/usr/bin/env bash
# Daily PostgreSQL backup. Run on the server (by cron): bash ~/vibetalk/backup.sh
# Makes a compressed SQL dump, checks that it is complete, keeps the last KEEP copies.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-$HOME/backups}"
KEEP="${KEEP:-7}"
CONTAINER="${CONTAINER:-vibetalk-db}"
DB_USER="${DB_USER:-vibetalk}"
DB_NAME="${DB_NAME:-vibetalk}"

mkdir -p "$BACKUP_DIR"
stamp="$(date +%Y%m%d-%H%M%S)"
part="$BACKUP_DIR/.vibetalk-$stamp.sql.gz.part"   # unfinished file: never mistaken for a backup
final="$BACKUP_DIR/vibetalk-$stamp.sql.gz"
trap 'rm -f "$part"' EXIT

echo ">> $(date -Is) dump $DB_NAME from $CONTAINER"
docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --no-owner --no-privileges | gzip > "$part"

# 1) the archive is not corrupted, 2) pg_dump reached its last line (the dump is not cut off)
gzip -t "$part"
gzip -dc "$part" | tail -n 5 | grep -q "PostgreSQL database dump complete" \
  || { echo "ERROR: dump is incomplete"; exit 1; }

mv "$part" "$final"
echo ">> saved $final ($(du -h "$final" | cut -f1))"

# keep only the newest KEEP backups
ls -1t "$BACKUP_DIR"/vibetalk-*.sql.gz | tail -n +"$((KEEP + 1))" | xargs -r rm --
echo ">> backups now: $(ls -1 "$BACKUP_DIR"/vibetalk-*.sql.gz | wc -l)"
