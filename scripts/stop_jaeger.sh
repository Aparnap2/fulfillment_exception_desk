#!/usr/bin/env bash
set -euo pipefail
docker stop fed-jaeger 2>/dev/null || true
docker rm fed-jaeger 2>/dev/null || true
