#!/usr/bin/env bash
# Restore drill: makes a fresh backup, restores it into a SEPARATE temporary database
# and checks that every table has the same number of rows as the live database.
# The live database is not touched. Run: bash ~/vibetalk/restore-test.sh
#
# Main bot database (default):   bash ~/vibetalk/restore-test.sh
# Kids bot database:             BACKUP_DIR=$HOME/backups-kids DB_NAME=vibetalk_kids bash ~/vibetalk/restore-test.sh
# The tables are discovered automatically; set TABLES="a b c" to check only some of them.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-$HOME/backups}"
CONTAINER="${CONTAINER:-vibetalk-db}"
DB_USER="${DB_USER:-vibetalk}"
DB_NAME="${DB_NAME:-vibetalk}"
TMP_DB="restore_test"

psql_in() { docker exec -i "$CONTAINER" psql -U "$DB_USER" -v ON_ERROR_STOP=1 -q "$@"; }

if [ -z "${TABLES:-}" ]; then
  TABLES="$(psql_in -d "$DB_NAME" -At -c "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1" | tr '\n' ' ')"
fi
if [ -z "${TABLES// /}" ]; then
  echo "ERROR: no tables found in $DB_NAME, nothing to check"
  exit 1
fi

counts() {  # counts <database> -> "users=1 vocabulary=0 ..."
  local out="" t n
  for t in $TABLES; do
    n="$(psql_in -d "$1" -At -c "SELECT COUNT(*) FROM $t")"
    out="$out $t=$n"
  done
  echo "${out# }"
}

trap 'psql_in -d postgres -c "DROP DATABASE IF EXISTS $TMP_DB" >/dev/null 2>&1 || true' EXIT

bash "$(dirname "$0")/backup.sh"
latest="$(ls -1t "$BACKUP_DIR"/vibetalk-*.sql.gz | head -n 1)"
echo ">> restoring $latest into temporary database $TMP_DB"

psql_in -d postgres -c "DROP DATABASE IF EXISTS $TMP_DB" -c "CREATE DATABASE $TMP_DB"
gzip -dc "$latest" | psql_in -d "$TMP_DB" > /dev/null

live="$(counts "$DB_NAME")"
restored="$(counts "$TMP_DB")"
echo "live:     $live"
echo "restored: $restored"

if [ "$live" = "$restored" ]; then
  echo "OK: backup restores correctly ($DB_NAME)"
else
  echo "ERROR: row counts differ (if the bot wrote data during the test, just run it again)"
  exit 1
fi
