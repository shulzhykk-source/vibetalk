#!/usr/bin/env bash
# Update the bot on the server. The GitHub robot runs this over SSH.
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

echo "==> Starting"
IMAGE="$IMAGE" docker compose up -d

echo "==> Waiting for the bot to become healthy"
for i in $(seq 1 36); do
  STATUS="$(docker inspect --format '{{.State.Health.Status}}' vibetalk 2>/dev/null || echo none)"
  echo "    check $i: $STATUS"
  if [ "$STATUS" = "healthy" ]; then
    echo "$IMAGE" > .current_image
    echo "==> Done: running $IMAGE"
    exit 0
  fi
  sleep 5
done

echo "==> The bot did not become healthy. Last logs:"
docker compose logs --tail 30 || true

if [ -n "$PREV" ]; then
  echo "==> Rolling back to $PREV"
  IMAGE="$PREV" docker compose up -d
else
  echo "==> Nothing to roll back to (first deploy)"
fi
exit 1