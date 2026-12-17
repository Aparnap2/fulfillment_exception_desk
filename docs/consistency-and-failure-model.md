# Consistency and Failure Model — V1.1

## Authoritative Store Policy

- **PostgreSQL is the authoritative source of truth.** Redis is disposable acceleration and coordination infrastructure—never a second source of truth.
- **Strong consistency** is enforced via PostgreSQL ACID transactions, unique constraints, row locks (`FOR UPDATE` / `SKIP LOCKED`), and optimistic concurrency (`cases.version`) for:
  - Case status transitions and `closed_at`
  - Resolution proposals, approvals, execution states, and verifications
  - Append-only `activities` audit trail
  - `idempotency_records` and `outbox_events`
  - `user_sessions` and `tenant_memberships`
- **Eventual consistency** is accepted for:
  - Redis-cached dashboard aggregates (`dashboard:{tenant_id}`, 30s TTL, invalidated on commit)
  - Integration health status probes

## Degraded Operating Modes

| Mode | Trigger | Behavior |
| --- | --- | --- |
| **Normal** | PostgreSQL, Redis, Mockoon, LLM healthy | Full functionality with Redis caching and AI-assisted analysis |
| **Degraded Intelligence** | LLM timeout, 404/5xx, auth error, or circuit open | Deterministic rules, templates, and manual classification keep 100% of case workflows operational |
| **Degraded Infrastructure** | Redis unreachable | Cache bypasses to PostgreSQL; rate limiter uses bounded in-memory sliding-window fallback |
| **Degraded Integrations** | Mockoon / 3PL unreachable | Outbox preserves pending dispatch; follow-up marked `failed` with error details preserved |
| **Critical Outage** | PostgreSQL unreachable | Writes rejected with HTTP 503; `/ready` returns 503; no uncommitted operations acknowledged |
