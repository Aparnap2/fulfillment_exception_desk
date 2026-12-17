#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="fed-postgres"
if docker ps --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  docker stop "${CONTAINER_NAME}" >/dev/null
  echo "Stopped ${CONTAINER_NAME}."
else
  echo "${CONTAINER_NAME} is not running."
fi
