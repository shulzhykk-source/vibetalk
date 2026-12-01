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

read -r -p "This rebuilds the normal layout (the bot stops for about a minute). Type YES to continue: " answer
[ "$answer" = "YES" ] || { echo "Cancelled"; exit 1; }

start=$SECONDS
dump="$HOME/failback-$(date +%Y%m%d-%H%M%S).sql"

echo ">> 1/6 stopping the bot"
docker stop vibetalk > /dev/null

echo ">> 2/6 saving all data from the promoted replica to $dump"
docker exec "$REPLICA" pg_dump -U "$DB_USER" -d vibetalk --no-owner --no-privileges > "$dump"
tail -n 5 "$dump" | grep -q "PostgreSQL database dump complete" \
  || { echo "ERROR: dump is incomplete, nothing was changed"; exit 1; }

echo ">> 3/6 starting the old primary"
docker start "$PRIMARY" > /dev/null
until docker exec "$PRIMARY" pg_isready -U "$DB_USER" -d postgres -q; do sleep 2; done

echo ">> 4/6 loading the data into the old primary (its own copy of the database is replaced)"
docker exec "$PRIMARY" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -q \
  -c "DROP DATABASE IF EXISTS vibetalk WITH (FORCE)" -c "CREATE DATABASE vibetalk"
docker exec -i "$PRIMARY" psql -U "$DB_USER" -d vibetalk -v ON_ERROR_STOP=1 -q < "$dump" > /dev/null

echo ">> 5/6 removing the promoted replica together with its data (it is rebuilt from the primary)"
docker rm -f "$REPLICA" > /dev/null
docker volume rm "$(docker volume ls -q --filter name=pgreplica)" > /dev/null

echo ">> 6/6 starting everything in the normal layout"
IMAGE="$(cat .current_image)" docker compose up -d

for _ in $(seq 1 36); do
  status="$(docker inspect -f '{{.State.Health.Status}}' vibetalk 2>/dev/null || echo none)"
  if [ "$status" = "healthy" ]; then
    echo "OK: back to normal in $((SECONDS - start)) seconds (the replica needs about a minute more to copy the data)"
    echo "   a copy of the data is kept in $dump"
    exit 0
  fi
  sleep 5
done
echo "ERROR: the bot did not become healthy. Logs:"
docker logs --tail 30 vibetalk
exit 1
