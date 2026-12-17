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


[e2e-walkthrough.webm](https://github.com/user-attachments/assets/ca4757be-54d3-4a4a-941b-6617c91a959c)



Full browser E2E recording (Playwright Chromium against live PostgreSQL + Redis + Mockoon + FastAPI + Vite):

<video src="docs/media/e2e-walkthrough.webm" controls width="100%">
  Your browser does not support inline video playback.
</video>

- **Direct video file:** [docs/media/e2e-walkthrough.webm](docs/media/e2e-walkthrough.webm)

### 0. Operator Login (Tenant-Scoped Session)
- Demo Admin: `ops.manager@brand.example` / `DemoPassword123!`
- Demo Operator (no resolution approval permission): `ops.associate@brand.example` / `DemoPassword123!`

![Operator Login](docs/media/00-login.png)

### 1. Operations Dashboard
![Operations Dashboard](docs/media/01-dashboard.png)

### 2. Exceptions Queue & Search (`ORD-10482`)
![Exceptions Queue](docs/media/02-cases-list.png)

### 3. Case Detail (`ORD-10482` / `FED-1001`)
![Case Detail ORD-10482](docs/media/03-case-detail-ord10482.png)

### 4. Warehouse Follow-up Dispatched via Mockoon
![Warehouse Follow-up](docs/media/04-warehouse-followup.png)

### 5. Idempotent CSV Imports
![CSV Imports](docs/media/05-csv-imports.png)

### 6. Mockoon Integration Health
![Integrations Status](docs/media/06-integrations.png)

---

## Backend Observability, Monitoring & LLM/Agent Tracing

### 7. Structured JSON Logs (`structlog` + `X-Correlation-ID`)
![Backend Structured Logs](docs/media/07-backend-structured-logs.png)

### 8. Monitoring Probes (`/ready` & `/metrics`)
![Monitoring Metrics and Health](docs/media/08-monitoring-metrics-health.png)

### 9. LLM Telemetry & LangGraph Agent Execution Trace (`agent_runs`, `agent_steps`, `llm_telemetry`)
![LLM and Agent Tracing](docs/media/09-llm-agent-tracing.png)

---

## Known Limitations (V1)

- **Development-only auth:** Single default operator identity (`ops.manager@brand.example`); no login, RBAC, or multi-tenant isolation.
- **Mockoon adapters:** External ecommerce, 3PL, support, and warehouse communication endpoints are simulated by Mockoon.
- **Local file references:** Evidence attachments use local development storage (`./data/uploads`) rather than S3/object storage.
- **Synchronous CSV processing:** CSV imports run synchronously per request (sufficient for V1 file sizes up to 5 MB).
