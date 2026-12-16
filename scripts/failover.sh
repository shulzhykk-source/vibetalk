#!/usr/bin/env bash
# FAILOVER: the primary database is down (or we are rehearsing that).
# Promotes the replica to be the new primary and points the bots (main and kids) at it.
#
# WARNING: after this script the OLD primary must NOT be started by hand or by a deploy:
# two writable databases at once ("split brain") would lose data. Go back to the normal
# layout only with failback.sh.
#
# Usage on the server: bash ~/vibetalk/failover.sh
set -euo pipefail
cd "$(dirname "$0")"

PRIMARY="${PRIMARY:-vibetalk-db}"
REPLICA="${REPLICA:-vibetalk-db-replica}"
DB_USER="${DB_USER:-vibetalk}"

[ -s .current_image ] || { echo "ERROR: .current_image is missing (no deploy has ever succeeded?)"; exit 1; }

read -r -p "This STOPS $PRIMARY and promotes $REPLICA. Type YES to continue: " answer
[ "$answer" = "YES" ] || { echo "Cancelled"; exit 1; }

start=$SECONDS
echo ">> 1/4 stopping the primary (simulating a crash)"
docker stop "$PRIMARY" > /dev/null

echo ">> 2/4 promoting the replica"
docker exec "$REPLICA" psql -U "$DB_USER" -d postgres -At -c "SELECT pg_promote(true, 60)" > /dev/null
in_recovery="$(docker exec "$REPLICA" psql -U "$DB_USER" -d postgres -At -c "SELECT pg_is_in_recovery()")"
[ "$in_recovery" = "f" ] || { echo "ERROR: the replica is still read-only"; exit 1; }
echo "   the replica now accepts writes"

# The kids bot is switched too, but only on a server where it is set up (its secrets file is filled in).
# It reads the database host from DB_HOST (docker-compose.yml: KIDS_DB_HOST), the secrets file stays untouched.
BOTS="bot"
CONTAINERS="vibetalk"
if [ -s .env.kids ]; then
  BOTS="bot kids"
  CONTAINERS="vibetalk vibetalk-kids"
fi

echo ">> 3/4 pointing the bots at the replica: $BOTS"
# shellcheck disable=SC2086
IMAGE="$(cat .current_image)" DB_HOST=db-replica docker compose up -d --no-deps $BOTS

echo ">> 4/4 waiting for healthy: $CONTAINERS"
for _ in $(seq 1 36); do
  ok=0
  for c in $CONTAINERS; do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$c" 2>/dev/null || echo none)"
    [ "$status" = "healthy" ] || ok=1
  done
  if [ "$ok" = "0" ]; then
    echo "OK: failover finished in $((SECONDS - start)) seconds. Now write to the bots in Telegram to check."
    exit 0
  fi
  sleep 5
done
echo "ERROR: not everything became healthy. Logs:"
for c in $CONTAINERS; do docker logs --tail 30 "$c"; done
exit 1
