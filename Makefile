.PHONY: setup up down db-up db-down migrate seed api web mockoon dev test lint typecheck build

setup:
	cd services/api && uv sync
	cd apps/web && pnpm install

db-up:
	bash scripts/start_db.sh

db-down:
	bash scripts/stop_db.sh

up:
	docker compose up -d

down:
	docker compose down

migrate:
	cd services/api && uv run alembic upgrade head

seed:
	cd services/api && uv run python -m app.seed

api:
	cd services/api && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd apps/web && pnpm dev

mockoon:
	mockoon-cli start --data ./mockoon/environments/fed-mockoon.json --port 3001

test:
	cd services/api && uv run pytest -v
	cd apps/web && pnpm test

lint:
	cd services/api && uv run ruff check .
	cd apps/web && pnpm lint

typecheck:
	cd services/api && uv run mypy app
	cd apps/web && pnpm typecheck

build:
	cd apps/web && pnpm build
