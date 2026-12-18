# Fulfillment Exception Desk — V1.1

Operations workspace for US apparel and accessories ecommerce teams to investigate missing-item and short-shipment fulfillment exceptions from intake through warehouse follow-up, human-approved resolution, and verified closure.

> **Scope & Safety Notice:** V1.1 adds Argon2id authentication, HTTP-only session cookies, CSRF protection, tenant isolation, Redis cache-aside & rate limiting, persistent `Idempotency-Key` & transactional outbox, package/shipment-event modeling, and evidence-grounded LLM assistance with deterministic fallback. Before onboarding live customer data in production, configure HTTPS (`COOKIE_SECURE=true`), managed secrets, encrypted PostgreSQL backups, and live vendor API adapters.

---

## Architecture

```mermaid
flowchart LR
    Web["React + TypeScript SPA (Vite :5173)"] -->|"/api/v1 (Session Cookie + CSRF)"| API["FastAPI Modular Monolith (:8000)"]
    API -->|"Authoritative Source of Truth"| DB[("PostgreSQL 16 (:5432)")]
    API -->|"Disposable Cache & Rate Limits"| Redis[("Redis 7 (:6379)")]
    API -->|"Adapter Interfaces"| Mockoon["Mockoon CLI (:3001)"]
    API -->|"Structured Outputs + Fallback"| LLM["OpenRouter / OpenAI-Compatible LLM"]
```

## Case Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> new
    new --> context_gathering
    new --> investigating
    new --> duplicate
    new --> cancelled
    context_gathering --> investigating
    context_gathering --> waiting_for_warehouse
    investigating --> waiting_for_warehouse
    investigating --> evidence_received
    investigating --> resolution_proposed
    investigating --> unable_to_resolve
    waiting_for_warehouse --> evidence_received
    waiting_for_warehouse --> investigating
    waiting_for_warehouse --> resolution_proposed
    evidence_received --> investigating
    evidence_received --> waiting_for_warehouse
    evidence_received --> resolution_proposed
    resolution_proposed --> awaiting_approval
    resolution_proposed --> executing_resolution
    resolution_proposed --> verified_closed
    awaiting_approval --> executing_resolution
    awaiting_approval --> investigating
    executing_resolution --> verified_closed
    executing_resolution --> unable_to_resolve
    verified_closed --> reopened
    unable_to_resolve --> reopened
    cancelled --> reopened
    duplicate --> reopened
    reopened --> investigating
```

---

## Prerequisites

- **Python** 3.12 and **uv**
- **Node.js** LTS (22+) and **pnpm**
- **Docker** (with `postgres:16-alpine`)
- **Mockoon CLI** (`@mockoon/cli/9.5.0`) or Mockoon Desktop

## Quick Start (Verified Local Commands)

### 1. Environment Configuration

```bash
cp .env.example .env
```

### 2. Start PostgreSQL & Redis

Using the helper scripts (single containers, `postgres:16-alpine` and `redis:7-alpine`):

```bash
bash scripts/start_db.sh
bash scripts/start_redis.sh
```

Or via Docker Compose (starts PostgreSQL, Redis, and Mockoon):

```bash
docker compose up -d
```

### 3. Install Backend Dependencies, Migrate & Seed

```bash
cd services/api
uv sync
uv run alembic upgrade head
uv run python -m app.seed
```

### 4. Start Mockoon (if not started via Docker Compose)

```bash
mockoon-cli start --data ./mockoon/environments/fed-mockoon.json --port 3001
```

### 5. Start the Backend API

```bash
cd services/api
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API docs (OpenAPI): `http://localhost:8000/docs`

### 6. Install & Start the Frontend

```bash
cd apps/web
pnpm install
pnpm dev
```

Open `http://localhost:5173`.

---

## Running Tests & Quality Checks

```bash
# Backend typecheck, lint, and tests (PostgreSQL test DB: fulfillment_exception_desk_test)
cd services/api
uv run mypy app
uv run ruff check app tests
uv run pytest -v

# Frontend typecheck, tests, and production build
cd apps/web
pnpm typecheck
pnpm test
pnpm build
```

---

## E2E Walkthrough & Screenshots

Full browser E2E recording (Playwright Chromium against live PostgreSQL + Redis + Mockoon + OpenRouter `openrouter/free` + FastAPI + Vite):

![E2E Walkthrough](docs/media/e2e-walkthrough.gif)

- **Full-resolution video (WebM):** [docs/media/e2e-walkthrough.webm](docs/media/e2e-walkthrough.webm)
- **Animated preview (GIF):** [docs/media/e2e-walkthrough.gif](docs/media/e2e-walkthrough.gif)

### 0. Operator Login (Tenant-Scoped Session)
- Demo Admin: `ops.manager@brand.example` / `DemoPassword123!`
- Demo Operator (no resolution approval permission): `ops.associate@brand.example` / `DemoPassword123!`

![Operator Login](docs/media/00-login.png)

### 1. Agent Command Center
![Agent Command Center](docs/media/01-dashboard.png)

### 2. Human Approval Center
![Human Approval Center](docs/media/13-approval-center.png)

### 3. Exceptions Queue & Search (`ORD-10482`)
![Exceptions Queue](docs/media/02-cases-list.png)

### 4. Investigation Workspace & 5-Tab Agent Explorer (`ORD-10482` / `FED-1001`)
![Case Detail ORD-10482](docs/media/03-case-detail-ord10482.png)

### 5. Warehouse Follow-up Dispatched via Mockoon
![Warehouse Follow-up](docs/media/04-warehouse-followup.png)

### 6. Idempotent CSV Imports
![CSV Imports](docs/media/05-csv-imports.png)

### 7. Mockoon Integration Simulator Health
![Integrations Status](docs/media/06-integrations.png)

---

## Backend Observability, Docker/DB Transactions & API Visualization

### 8. Structured JSON Logs (`structlog` + `X-Correlation-ID` + OpenRouter)
![Backend Structured Logs](docs/media/07-backend-structured-logs.png)

### 9. Monitoring Probes (`/ready` & `/metrics`)
![Monitoring Metrics and Health](docs/media/08-monitoring-metrics-health.png)

### 10. LLM Telemetry & LangGraph Agent Execution Trace (`agent_runs`, `agent_steps`, `llm_telemetry`)
![LLM and Agent Tracing](docs/media/09-llm-agent-tracing.png)

### 11. Docker Infrastructure, PostgreSQL Logs & Live Transactions (`pg_stat_database`)
![Docker and PostgreSQL Transactions](docs/media/10-docker-postgres-logs-transactions.png)

### 12. FastAPI OpenAPI / Swagger API Visualization (`/docs`)
![FastAPI OpenAPI Docs](docs/media/11-fastapi-openapi-docs.png)

### 13. Mockoon External Integration Simulator Endpoints (`:3001`)
![Mockoon Simulator Endpoints](docs/media/12-mockoon-simulator-endpoints.png)

### 14. Jaeger Distributed Trace Waterfall (`OTLP :4318` / UI `:16686`)
Start Jaeger on demand (one container at a time): `./scripts/start_jaeger.sh` (set `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318/v1/traces`), stop with `./scripts/stop_jaeger.sh`.

![Jaeger Distributed Traces](docs/media/14-jaeger-distributed-traces.png)

### 15. Arize Phoenix Agent & LLM Trace Explorer (`OTLP :6006/v1/traces` / UI `:6006`)
Start Arize Phoenix on demand: `./scripts/start_phoenix.sh` (set `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:6006/v1/traces`), stop with `./scripts/stop_phoenix.sh`.

![Arize Phoenix Traces](docs/media/15-arize-phoenix-llm-traces.png)

---

## Known Limitations (V1.5)

- **Lexical retrieval:** Currently uses PostgreSQL full-text search (`ts_rank_cd`) combined with `pgvector` via Reciprocal Rank Fusion (RRF), labeled accurately as `postgres_fts_ts_rank_cd` (not BM25).
- **OTLP export:** OpenTelemetry SDK instrumentation writes correlated spans to PostgreSQL `trace_spans` and exports over OTLP HTTP when `OTEL_EXPORTER_OTLP_ENDPOINT` (Arize Phoenix / Jaeger) is configured.
- **Mockoon adapters:** External ecommerce, 3PL, support, and warehouse communication endpoints are simulated by `@mockoon/cli`.
- **Local file references:** Evidence attachments use local development storage rather than S3/object storage.
