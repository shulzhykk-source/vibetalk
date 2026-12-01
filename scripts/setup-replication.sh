#!/usr/bin/env bash
# One-time (safe to repeat) setup of the PRIMARY for replication. Run on the server:
#   bash ~/vibetalk/setup-replication.sh
# Needs REPLICATION_PASSWORD in ~/vibetalk/.env. Creates: the replication role, the replication
# slot and the pg_hba.conf rule that lets the replica connect.
set -euo pipefail
cd "$(dirname "$0")"

CONTAINER="${CONTAINER:-vibetalk-db}"
DB_USER="${DB_USER:-vibetalk}"
SLOT="${SLOT:-replica1}"

pw="$(grep '^REPLICATION_PASSWORD=' .env | head -n 1 | cut -d= -f2-)"
[ -n "$pw" ] || { echo "ERROR: REPLICATION_PASSWORD is missing in .env"; exit 1; }

echo ">> role and slot"
docker exec -i "$CONTAINER" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -q -v pw="$pw" -v slot="$SLOT" <<'SQL'
SELECT format('CREATE ROLE replicator WITH REPLICATION LOGIN PASSWORD %L', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') \gexec
SELECT format('ALTER ROLE replicator WITH PASSWORD %L', :'pw') \gexec
SELECT pg_create_physical_replication_slot(:'slot')
 WHERE NOT EXISTS (SELECT 1 FROM pg_replication_slots WHERE slot_name = :'slot');
SQL

echo ">> pg_hba.conf rule"
docker exec "$CONTAINER" sh -c \
  'grep -q "^host replication replicator" "$PGDATA/pg_hba.conf" || echo "host replication replicator all scram-sha-256" >> "$PGDATA/pg_hba.conf"'
docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -At -c "SELECT pg_reload_conf()" > /dev/null

echo "OK: primary is ready for the replica"
