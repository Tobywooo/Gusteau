#!/bin/bash
# Installs or updates the Gusteau site on the Unraid server. Safe to run every few minutes (User Scripts plugin):
# it does nothing unless GitHub has published a newer image, and goes back to the old image if the new one fails.
set -euo pipefail
cd "$(dirname "$0")"

IMAGE="ghcr.io/tobywooo/gusteau-web:latest"
NAME="gusteau-web"
WEB_PORT=$(grep -E '^WEB_PORT=' .env | cut -d= -f2 | tr -d '[:space:]')
WEB_PORT=${WEB_PORT:-8085}

start() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --env-file .env -p "$WEB_PORT:8080" --restart unless-stopped \
    --memory 256m --security-opt no-new-privileges "$1" >/dev/null
}

healthy() {
  for _ in $(seq 1 15); do
    curl -fsS --max-time 3 "http://127.0.0.1:$WEB_PORT/healthz" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

docker pull -q "$IMAGE" >/dev/null
new=$(docker image inspect -f '{{.Id}}' "$IMAGE")
old=$(docker inspect -f '{{.Image}}' "$NAME" 2>/dev/null || true)

if [ "${1:-}" != "--force" ]; then   # --force restarts the container, for example after editing .env
  [ "$new" = "$old" ] && exit 0
  [ "$new" = "$(cat .failed-image 2>/dev/null || true)" ] && exit 0
fi

echo "$(date '+%F %T') Starting $new"
start "$new"
if healthy; then
  rm -f .failed-image
  echo "Gusteau is running on port $WEB_PORT."
  exit 0
fi

echo "The new version did not start:"
docker logs --tail 20 "$NAME" || true
if [ -n "$old" ] && [ "$old" != "$new" ]; then
  echo "$new" > .failed-image   # don't try this image again
  start "$old"
  healthy && echo "Went back to the previous version."
fi
exit 1
