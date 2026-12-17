#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="fed-postgres"
PG_USER="${POSTGRES_USER:-fed_user}"
PG_PASS="${POSTGRES_PASSWORD:-fed_dev_password}"
PG_DB="${POSTGRES_DB:-fulfillment_exception_desk}"
PG_PORT="${POSTGRES_PORT:-5432}"

if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  docker start "${CONTAINER_NAME}" >/dev/null
else
  docker run -d \
    --name "${CONTAINER_NAME}" \
    -e POSTGRES_USER="${PG_USER}" \
    -e POSTGRES_PASSWORD="${PG_PASS}" \
    -e POSTGRES_DB="${PG_DB}" \
    -p "${PG_PORT}:5432" \
    -v fed_pg_data:/var/lib/postgresql/data \
    postgres:16-alpine >/dev/null
fi

echo "Waiting for PostgreSQL (${CONTAINER_NAME})..."
for i in $(seq 1 30); do
  if docker exec "${CONTAINER_NAME}" pg_isready -U "${PG_USER}" -d "${PG_DB}" >/dev/null 2>&1; then
    echo "PostgreSQL is ready on port ${PG_PORT}."
    exit 0
  fi
  sleep 1
done

echo "PostgreSQL failed to become ready in time." >&2
exit 1
