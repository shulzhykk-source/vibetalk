#!/usr/bin/env bash
# Update the bots on the server. The GitHub robot runs this over SSH.
# Needs: IMAGE (which image to run) and GHCR_USER. The registry password comes from stdin.
set -euo pipefail

cd "$HOME/vibetalk"

: "${IMAGE:?IMAGE is required}"
: "${GHCR_USER:?GHCR_USER is required}"

echo "==> Logging in to the registry"
docker login ghcr.io -u "$GHCR_USER" --password-stdin
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT

PREV=""
if [ -f .current_image ]; then
  PREV="$(cat .current_image)"
fi
echo "==> Currently running: ${PREV:-nothing}"

echo "==> Pulling $IMAGE"
docker pull "$IMAGE"

# The kids database and its role live in the shared Postgres container. Make sure they exist before the kids bot
# starts (a brand-new server has neither). Skipped when .env.kids is empty. A problem here is reported loudly
# but does not stop the deploy of the main bot.
if [ -s .env.kids ] && [ -f init-kids-db.sh ]; then
  echo "==> Making sure the kids database exists"
  IMAGE="$IMAGE" docker compose up -d db
  for i in $(seq 1 24); do
    if [ "$(docker inspect --format '{{.State.Health.Status}}' vibetalk-db 2>/dev/null || echo none)" = "healthy" ]; then
      break
    fi
    sleep 5
  done
  bash init-kids-db.sh || echo "WARNING: kids database check failed, see the message above"
fi

echo "==> Starting"
IMAGE="$IMAGE" docker compose up -d

# The main bot is always checked. The kids bot only when its secrets file is filled in
# (a fresh or test server has an empty .env.kids and the kids bot is not expected to run there).
CONTAINERS="vibetalk"
if [ -s .env.kids ]; then
  CONTAINERS="vibetalk vibetalk-kids"
fi

all_healthy() {
  local ok=0 c status
  for c in $CONTAINERS; do
    status="$(docker inspect --format '{{.State.Health.Status}}' "$c" 2>/dev/null || echo none)"
    echo "    $c: $status"
    [ "$status" = "healthy" ] || ok=1
  done
  return "$ok"
}

echo "==> Waiting for healthy: $CONTAINERS"
for i in $(seq 1 36); do
  echo "  check $i"
  if all_healthy; then
    echo "$IMAGE" > .current_image
    echo "==> Done: running $IMAGE"
    # Metrics and dashboards are optional: they start only where monitoring/.env (the Grafana password) exists.
    # They are a separate compose project and never decide whether this deploy succeeded.
    if [ -s monitoring/.env ] && [ -f monitoring/docker-compose.yml ]; then
      echo "==> Updating monitoring"
      # Alertmanager runs as the deploy user (so it can read the token file) and gets its Telegram settings from .env.
      export MONITORING_UID="$(id -u)" MONITORING_GID="$(id -g)"
      bash monitoring/init-alerting.sh \
        || echo "WARNING: the alert config was not written, so no Telegram alerts from Prometheus (the bots are fine)"
      docker compose -f monitoring/docker-compose.yml --env-file monitoring/.env up -d \
        || echo "WARNING: monitoring did not start (the bots are fine), see the message above"
    fi
    exit 0
  fi
  sleep 5
done

echo "==> Not everything became healthy. Last logs:"
docker compose logs --tail 30 || true

if [ -n "$PREV" ]; then
  echo "==> Rolling back to $PREV"
  IMAGE="$PREV" docker compose up -d
else
  echo "==> Nothing to roll back to (first deploy)"
fi
exit 1
