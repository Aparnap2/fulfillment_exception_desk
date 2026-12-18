#!/usr/bin/env bash
set -euo pipefail

if docker ps -a --format '{{.Names}}' | grep -q '^fed-phoenix$'; then
  docker start fed-phoenix >/dev/null
else
  docker run -d \
    --name fed-phoenix \
    -p 6006:6006 \
    -e PHOENIX_ENABLE_AUTH=false \
    arizephoenix/phoenix:latest
fi

echo "Arize Phoenix UI: http://127.0.0.1:6006"
echo "OTLP HTTP endpoint: http://127.0.0.1:6006/v1/traces"
