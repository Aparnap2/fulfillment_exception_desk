# Operations Runbook — V1.1

## Startup

1. Start PostgreSQL & Redis:
   ```bash
   bash scripts/start_db.sh
   bash scripts/start_redis.sh
   ```
   Or via Docker Compose: `docker compose up -d`
2. Apply migrations & bootstrap demo tenant/users/data:
   ```bash
   cd services/api
   uv sync
   uv run alembic upgrade head
   uv run python -m app.seed
   ```
3. Start Mockoon, API, and Frontend:
   ```bash
   mockoon-cli start --data ./mockoon/environments/fed-mockoon.json --port 3001
   cd services/api && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   cd apps/web && pnpm install && pnpm dev
   ```

## Backup & Restore (PostgreSQL)

```bash
# Logical backup
docker exec fed-postgres pg_dump -U fed_user -Fc fulfillment_exception_desk > backup_$(date +%Y%m%d).dump

# Restore into a fresh database
docker exec -i fed-postgres pg_restore -U fed_user -d fulfillment_exception_desk --clean --if-exists < backup_YYYYMMDD.dump
```

## Rollback Limitations

- Forward-only schema migrations are preferred for pilot deployments. Downgrading `ec3c9ad4182b` or `d6fa81e1fbc4` drops tenant/auth or package/shipment-event tables; always take a `pg_dump` backup before running migrations.

## Incident Recovery

- **Redis Down:** `/ready` reports `redis: degraded_bypass`. Core workflows continue via PostgreSQL and bounded in-memory rate-limit fallback. Restart `fed-redis` (`bash scripts/start_redis.sh`) for automatic recovery.
- **LLM Provider Down / Circuit Open:** `/ready` reports `llm_circuit_breaker: open`. Deterministic fallback preserves manual investigation, templates, and resolution approval.
- **PostgreSQL Down:** `/ready` returns `503`. All writes fail visibly with `503`. Restore PostgreSQL before resuming traffic.
