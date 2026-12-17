# Architecture — Fulfillment Exception Desk V1

## Overview

Fulfillment Exception Desk is a **modular monolith** backed by PostgreSQL, with a React + TypeScript SPA frontend and Mockoon-simulated external integrations.

```
apps/web (React + Vite + TanStack Query)
   │  HTTP / JSON (/api/v1)
   ▼
services/api (FastAPI)
   ├── api/routes          (Thin HTTP controllers, Pydantic validation)
   ├── application/        (Use cases: case_service, import_service, audit_service)
   ├── domain/             (State machine & domain rules, zero FastAPI imports)
   ├── infrastructure/     (SQLAlchemy 2 ORM, Mockoon adapters, SKIP LOCKED jobs, local storage)
   └── schemas/            (Strict request/response DTOs)
   │
   ├──▶ PostgreSQL 16 (Persistent state, JSONB audit metadata, NUMERIC money)
   └──▶ Mockoon :3001 (Simulated Shopify, 3PL, Gorgias, Warehouse Comms)
```

## Module Boundaries

1. **Thin API Controllers (`app/api/routes/`):** Parse HTTP input, invoke application services, and serialize Pydantic schemas. No ORM objects are returned directly.
2. **Domain Layer (`app/domain/`):** Houses the explicit `CaseStatus` state machine (`ALLOWED_TRANSITIONS` and `validate_transition`).
3. **Application Services (`app/application/services/`):** Orchestrate transactions, optimistic concurrency (`version` column), deterministic short-shipment detection, and append-only `Activity` audit logging.
4. **Infrastructure Layer (`app/infrastructure/`):**
   - **Database:** Synchronous SQLAlchemy 2.0 + `psycopg` + Alembic migrations.
   - **Integrations:** Abstract interfaces (`EcommerceProvider`, `FulfillmentProvider`, `SupportProvider`, `WarehouseCommunicationProvider`) implemented by `Mockoon*Provider` classes. Provider payloads are mapped to internal DTOs (`app/schemas/integrations.py`) so external schemas never leak into domain models.
   - **Jobs:** PostgreSQL-backed `background_jobs` table using `FOR UPDATE SKIP LOCKED` with bounded exponential backoff and `dead_letter` state.

## State Machine

Every status transition goes through `POST /api/v1/cases/{case_id}/transition`, which:
- Checks `version` for optimistic concurrency control (409 on stale update).
- Validates `(current_status, target_status)` against `ALLOWED_TRANSITIONS`.
- Updates `status` (and `closed_at` when entering/leaving closed states) and appends a `status_changed` `Activity` record in a single database transaction.

## Reliability Decisions

- **No silent failures:** Integration errors (e.g., Mockoon unreachable or HTTP 5xx) preserve the `WarehouseFollowUp` record with `status="failed"` and `error_message`, and log a `follow_up_failed` activity.
- **Idempotent imports:** Orders (`source`, `external_id`), OrderItems (`order_id`, `sku`), and Fulfillments (`order_id`, `external_id`) use unique constraints and nested savepoints so bad rows fail individually without corrupting valid rows.
- **Human-in-the-loop resolutions:** Customer-impacting resolutions cannot be verified/executed until `approval_status == "approved"`.
