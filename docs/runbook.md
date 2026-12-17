# Operations Runbook — Fulfillment Exception Desk V1

## Startup

1. Start PostgreSQL:
   ```bash
   bash scripts/start_db.sh
   ```
2. Apply migrations & seed demo data:
   ```bash
   cd services/api
   uv run alembic upgrade head
   uv run python -m app.seed
   ```
3. Start Mockoon:
   ```bash
   mockoon-cli start --data ./mockoon/environments/fed-mockoon.json --port 3001
   ```
4. Start API & Web:
   ```bash
   cd services/api && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   cd apps/web && pnpm dev
   ```

## Shutdown

```bash
# Stop PostgreSQL container
bash scripts/stop_db.sh

# Or if using docker compose:
docker compose down
```

## Reset Database & Reseed

```bash
docker exec fed-postgres psql -U fed_user -d postgres -c "DROP DATABASE IF EXISTS fulfillment_exception_desk;"
docker exec fed-postgres psql -U fed_user -d postgres -c "CREATE DATABASE fulfillment_exception_desk;"
cd services/api
uv run alembic upgrade head
uv run python -m app.seed
```

## Troubleshooting

- **Mockoon unreachable on `/integrations`:** Ensure `mockoon-cli` or the `fed-mockoon` container is listening on port `3001`. Failed warehouse follow-ups are preserved with `status=failed` and can be retried once Mockoon is up.
- **`mypy` pathspec error:** If `mypy` reports a `pathspec` import error under Python 3.13, use `ruff check app tests` and `pytest -v` or pin `pathspec<1.0` in dev dependencies.
- **Database connection refused:** Run `bash scripts/start_db.sh` and verify `docker ps` shows `fed-postgres` healthy on port `5432`.
