#!/usr/bin/env bash
# FAILBACK: return to the normal layout (primary = vibetalk-db, replica = vibetalk-db-replica)
# after failover.sh. All data written while the replica was the primary is KEPT:
# it is dumped from the promoted replica and loaded into the old primary.
#
# Usage on the server: bash ~/vibetalk/failback.sh
set -euo pipefail
cd "$(dirname "$0")"

PRIMARY="${PRIMARY:-vibetalk-db}"
REPLICA="${REPLICA:-vibetalk-db-replica}"
DB_USER="${DB_USER:-vibetalk}"

[ -s .current_image ] || { echo "ERROR: .current_image is missing"; exit 1; }

read -r -p "This rebuilds the normal layout (the bots stop for about a minute). Type YES to continue: " answer
[ "$answer" = "YES" ] || { echo "Cancelled"; exit 1; }

start=$SECONDS
stamp="$(date +%Y%m%d-%H%M%S)"
dump="$HOME/failback-$stamp.sql"
dump_kids="$HOME/failback-kids-$stamp.sql"

# The kids bot has its own database (vibetalk_kids) in the same Postgres. It must be carried back as well,
# otherwise everything the children did while the replica was the primary would be lost.
KIDS=0
CONTAINERS="vibetalk"
if [ -s .env.kids ]; then
  KIDS=1
  CONTAINERS="vibetalk vibetalk-kids"
fi

echo ">> 1/6 stopping the bots"
docker stop vibetalk > /dev/null
if [ "$KIDS" = "1" ]; then docker stop vibetalk-kids > /dev/null 2>&1 || true; fi

echo ">> 2/6 saving all data from the promoted replica to $dump"
docker exec "$REPLICA" pg_dump -U "$DB_USER" -d vibetalk --no-owner --no-privileges > "$dump"
tail -n 5 "$dump" | grep -q "PostgreSQL database dump complete" \
  || { echo "ERROR: dump is incomplete, nothing was changed"; exit 1; }
if [ "$KIDS" = "1" ]; then
  echo "   and the kids database to $dump_kids"
  docker exec "$REPLICA" pg_dump -U "$DB_USER" -d vibetalk_kids --no-owner --no-privileges > "$dump_kids"
  tail -n 5 "$dump_kids" | grep -q "PostgreSQL database dump complete" \
    || { echo "ERROR: kids dump is incomplete, nothing was changed"; exit 1; }
fi

echo ">> 3/6 starting the old primary"
docker start "$PRIMARY" > /dev/null
until docker exec "$PRIMARY" pg_isready -U "$DB_USER" -d postgres -q; do sleep 2; done

echo ">> 4/6 loading the data into the old primary (its own copy of the database is replaced)"
docker exec "$PRIMARY" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -q \
  -c "DROP DATABASE IF EXISTS vibetalk WITH (FORCE)" -c "CREATE DATABASE vibetalk"
docker exec -i "$PRIMARY" psql -U "$DB_USER" -d vibetalk -v ON_ERROR_STOP=1 -q < "$dump" > /dev/null
if [ "$KIDS" = "1" ]; then
  echo "   the kids database is replaced the same way (its role and database are recreated by init-kids-db.sh)"
  docker exec "$PRIMARY" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -q \
    -c "DROP DATABASE IF EXISTS vibetalk_kids WITH (FORCE)"
  DB_CONTAINER="$PRIMARY" DB_ADMIN="$DB_USER" bash ./init-kids-db.sh
  # loaded as the kids role itself, so the tables belong to it (local socket, no password needed inside the container)
  docker exec -i "$PRIMARY" psql -U kids -d vibetalk_kids -v ON_ERROR_STOP=1 -q < "$dump_kids" > /dev/null
fi

echo ">> 5/6 removing the promoted replica together with its data (it is rebuilt from the primary)"
docker rm -f "$REPLICA" > /dev/null
docker volume rm "$(docker volume ls -q --filter name=pgreplica)" > /dev/null

echo ">> 6/6 starting everything in the normal layout"
IMAGE="$(cat .current_image)" docker compose up -d

for _ in $(seq 1 36); do
  ok=0
  for c in $CONTAINERS; do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$c" 2>/dev/null || echo none)"
    [ "$status" = "healthy" ] || ok=1
  done
  if [ "$ok" = "0" ]; then
    echo "OK: back to normal in $((SECONDS - start)) seconds (the replica needs about a minute more to copy the data)"
    echo "   a copy of the data is kept in $dump"
    if [ "$KIDS" = "1" ]; then echo "   and for the kids bot in $dump_kids"; fi
    exit 0
  fi
  sleep 5
done
echo "ERROR: not everything became healthy. Logs:"
for c in $CONTAINERS; do docker logs --tail 30 "$c"; done
exit 1
