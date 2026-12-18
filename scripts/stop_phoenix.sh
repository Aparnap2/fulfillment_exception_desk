#!/usr/bin/env bash
set -euo pipefail
docker stop fed-phoenix 2>/dev/null || true
docker rm fed-phoenix 2>/dev/null || true
