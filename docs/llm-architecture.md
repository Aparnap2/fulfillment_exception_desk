# LLM Architecture & Safety — V1.1

## Role: Evidence-Grounded Investigation Assistant

The LLM (`app/infrastructure/llm/` + `app/application/services/llm_service.py`) interprets unstructured complaints, summarizes retrieved database evidence, drafts warehouse follow-ups, and suggests resolutions. **Deterministic code** owns all order/SKU matching, state transitions, approvals, and external dispatches.

## Safety & Guardrails

1. **Untrusted Input Isolation:** Customer complaints, support tickets, and warehouse responses are wrapped in `<*_UNTRUSTED_DATA>` delimiters with explicit instruction-ignoring rules.
2. **PII Redaction:** `redact_pii()` strips email addresses and phone numbers before sending text to external providers.
3. **Strict Schema & Grounding Validation:** Every response is validated via Pydantic v2 (`app/schemas/llm.py`). Unknown SKUs or fabricated `evidence_references` not present in PostgreSQL are rejected and routed to deterministic fallback.
4. **3-Level Fallback:** Primary OpenAI-compatible provider (OpenRouter) → Optional secondary provider → Deterministic rule/template fallback.
5. **Circuit Breaker & Budgets:** Opens after 3 transient failures (30s recovery), bounded concurrency (`Semaphore(5)`), per-tenant daily USD budget, per-user daily quota, and privacy-safe `llm_telemetry` (no raw prompts stored).
