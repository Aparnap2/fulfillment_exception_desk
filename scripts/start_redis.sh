#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="fed-redis"
REDIS_PORT="${REDIS_PORT:-6379}"

if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  docker start "${CONTAINER_NAME}" >/dev/null
else
  docker run -d \
    --name "${CONTAINER_NAME}" \
    -p "${REDIS_PORT}:6379" \
    redis:7-alpine >/dev/null
fi

echo "Waiting for Redis (${CONTAINER_NAME})..."
for i in $(seq 1 15); do
  if docker exec "${CONTAINER_NAME}" redis-cli ping >/dev/null 2>&1; then
    echo "Redis is ready on port ${REDIS_PORT}."
    exit 0
  fi
  sleep 1
done

echo "Redis failed to become ready in time." >&2
exit 1
