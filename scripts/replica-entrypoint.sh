#!/bin/sh
# Start of the replica container.
# First start: copy everything from the primary (pg_basebackup), mark the copy as a standby.
# Every start: run PostgreSQL; as a standby it keeps replaying changes streamed from the primary.
set -eu

PGDATA="${PGDATA:-/var/lib/postgresql/data}"
PRIMARY_HOST="${PRIMARY_HOST:-db}"
REPLICATION_USER="${REPLICATION_USER:-replicator}"
SLOT="${SLOT:-replica1}"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  echo ">> first start: copying data from $PRIMARY_HOST"
  # Retry: the primary may still be starting, or the replication role is not created yet.
  until find "$PGDATA" -mindepth 1 -delete \
        && PGPASSWORD="$REPLICATION_PASSWORD" pg_basebackup \
             -h "$PRIMARY_HOST" -U "$REPLICATION_USER" -D "$PGDATA" -X stream -S "$SLOT" -c fast -P; do
    echo ">> copy failed (primary not ready or replication not set up yet), retry in 5s"
    sleep 5
  done
  {
    echo "primary_conninfo = 'host=$PRIMARY_HOST user=$REPLICATION_USER password=$REPLICATION_PASSWORD application_name=$SLOT'"
    echo "primary_slot_name = '$SLOT'"
  } >> "$PGDATA/postgresql.auto.conf"
  touch "$PGDATA/standby.signal"      # this file turns the copy into a replica
  chmod 700 "$PGDATA"
  echo ">> copy done"
fi

exec postgres -c hot_standby=on "$@"
