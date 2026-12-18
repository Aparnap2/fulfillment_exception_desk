#!/usr/bin/env bash
set -euo pipefail

if docker ps -a --format '{{.Names}}' | grep -q '^fed-jaeger$'; then
  docker start fed-jaeger >/dev/null
else
  docker run -d \
    --name fed-jaeger \
    -p 16686:16686 \
    -p 4318:4318 \
    -e COLLECTOR_OTLP_ENABLED=true \
    jaegertracing/all-in-one:latest
fi

echo "Jaeger UI: http://127.0.0.1:16686"
echo "OTLP HTTP endpoint: http://127.0.0.1:4318/v1/traces"
