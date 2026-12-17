# SLOs and Performance Targets — V1.1

## Initial Pilot Targets

| Service Objective | Target | Measurement / Policy |
| --- | --- | --- |
| API availability in pilot | 99.5% monthly | `/health` and `/ready` probes |
| Normal API read latency | p95 < 500 ms | `http_request.duration_ms` structured logs |
| Normal API mutation latency | p95 < 800 ms | `http_request.duration_ms` structured logs |
| Cache fallback | Zero core workflow outage | Redis errors bypass to PostgreSQL |
| Duplicate business actions | Zero | `Idempotency-Key`, unique constraints, `FOR UPDATE` |
| Lost committed case updates | Zero | Optimistic concurrency (`cases.version`) |
| LLM request timeout | 30s default | Bounded retries + deterministic fallback |
| Background job retry | Bounded (`max_attempts=5`) | Exponential backoff + `dead_letter` |

## Repeatable Verification Commands

```bash
# Measure local API read/mutation latency (requires running API + Redis + Postgres)
cd services/api
uv run pytest -v
```

Note: Formal sustained load testing (e.g., `k6` / `locust` against staging hardware) is part of pilot deployment readiness and is not fabricated here.
