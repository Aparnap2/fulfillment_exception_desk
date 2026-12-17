# Acceptance Checkpoints — V1.1

| Checkpoint | Status | Verification Command | Observed Result | Remaining Risks |
| --- | --- | --- | --- | --- |
| **0. Reproducible Baseline** | **PASS** | `alembic upgrade head`, `uv run python -m app.seed`, `pnpm build` | Clean migrations, idempotent seed, frontend build passes | None for local dev |
| **1. Data Integrity** | **PASS** | `uv run pytest tests/test_v11_reliability.py tests/test_domain_corpus.py -v` | Idempotency replay/409, webhook dedup, double-approval lock, 20 split/partial & 15 out-of-order tracking tests pass | Sustained multi-process load test pending |
| **2. Security** | **PASS** | `uv run pytest tests/test_v11_security.py -v` | Unauthenticated 401, invalid creds 401, CSRF 403, expired/revoked sessions 401, RBAC 403, cross-tenant 404, login 429 all pass | HTTPS `COOKIE_SECURE=true` required in prod |
| **3. Resilience** | **PASS** | `uv run pytest tests/test_v11_edge_cases.py tests/test_v11_reliability.py -v` | PG 503, Redis bypass, LLM timeout/auth/circuit-breaker, Mockoon failure, job lease recovery & dead-letter replay pass | Formal PG backup/restore drill in staging |
| **4. Real LLM E2E** | **PARTIAL** | `RUN_LIVE_LLM_TESTS=true uv run pytest tests/e2e/test_live_llm.py -v -s` | Live `openrouter/free` HTTP 200 & schema fallback verified across 16/50 calls; full 50/50 run aborted for free-tier latency | Run full 50/50 suite on paid/low-latency model |
| **5. Operational Readiness** | **PASS** | `GET /health`, `GET /ready`, `GET /metrics`, `docs/operations-runbook.md` | Probes, correlation IDs, redacted logs, metrics, and runbook verified | External Prometheus/alerting wiring in prod |
