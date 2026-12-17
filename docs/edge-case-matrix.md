# Edge-Case Handling Matrix — V1.1

| Component | Failure / Edge Scenario | Expected Behavior | Recovery Strategy | Automated Test | Severity | Status |
| --- | --- | --- | --- | --- | --- | --- |
| PostgreSQL | Database unavailable | Reject writes; return 503; never claim success | Restore DB; `/ready` reports 503 until connected | `test_postgres_unavailable_returns_503_on_write` | P0 | Implemented & Tested |
| PostgreSQL | Concurrent case updates | Optimistic lock (`version`) returns 409 | Reload latest case version and retry | `test_full_case_investigation_to_verified_closure_and_reopen` | P0 | Implemented & Tested |
| PostgreSQL | Concurrent double approval | Row lock (`FOR UPDATE`) rejects second approval (422) | Return current approved state | `test_concurrent_double_approval_prevented` | P0 | Implemented & Tested |
| Redis | Connection lost | Bypass cache; continue via PostgreSQL; bounded rate-limit fallback | Automatic reconnect on next request | `test_redis_outage_bypasses_cache_without_breaking_api` | P0 | Implemented & Tested |
| Redis | Cache stampede | Short-lived NX lock (`acquire_stampede_lock`) | Falls back to DB on lock timeout | `redis_cache.py` | P1 | Implemented |
| LLM | Provider timeout / network | Bounded retry with jitter, then deterministic fallback | Circuit breaker opens after 3 failures | `test_llm_timeout_and_circuit_breaker_fallback` | P0 | Implemented & Tested |
| LLM | Authentication failure | Do not retry; do not open circuit breaker; fallback | Fix API key; manual workflow remains usable | `test_llm_auth_error_does_not_open_circuit_breaker_and_falls_back` | P0 | Implemented & Tested |
| LLM | Hallucinated evidence ID / SKU | Grounding validator rejects output -> fallback | Deterministic summary preserves real IDs | `test_llm_rejects_fabricated_evidence_id`, `test_llm_rejects_unknown_sku_and_handles_prompt_injection` | P0 | Implemented & Tested |
| LLM | Prompt injection | Untrusted tags + PII redaction; `requires_human_review=true` | Deterministic human approval gate | `test_llm_rejects_unknown_sku_and_handles_prompt_injection` | P0 | Implemented & Tested |
| 3PL / Outbox | Provider outage on dispatch | Outbox + follow-up marked `failed`; draft preserved | Reconcile or retry via outbox | `test_warehouse_provider_failure_preserves_failed_follow_up` | P0 | Implemented & Tested |
| 3PL / Case | Late warehouse response after closure | Record response & evidence without reopening closed case | Operator explicitly reopens if needed | `test_late_warehouse_response_after_case_closed_preserves_closed_status` | P1 | Implemented & Tested |
| Webhook | Duplicate delivery | Deduplicate by `(source, external_event_id)` | Return 200 acknowledged (`duplicate=true`) | `test_duplicate_webhook_deduplication` | P0 | Implemented & Tested |
| Carrier | Out-of-order tracking events | Preserve event; do not regress `package.status` | `ingest_shipment_event` compares `event_time` | `test_carrier_out_of_order_and_duplicate_events_reconciled` | P0 | Implemented & Tested |
| Domain | Split & legitimate partial fulfillment | Aggregate `FulfillmentLineItem` across fulfillments | Distinguish pending backorder from missing item | `test_split_and_legitimate_partial_fulfillment_no_false_missing_item` | P0 | Implemented & Tested |
| Background Job | Worker crash / expired lease | `recover_stale_jobs` resets expired `running` jobs | Dead-letter after `max_attempts`; `replay_dead_letter_job` | `test_background_job_lease_recovery_and_dead_letter_replay` | P1 | Implemented & Tested |
| Upload | Oversized or non-CSV file | Reject with 422 before parsing | Operator uploads valid UTF-8 CSV <= 5 MB | `test_oversized_and_malicious_upload_rejected` | P0 | Implemented & Tested |
| API | Client retries mutation | `Idempotency-Key` replays stored response; 409 on payload mismatch | Persistent `idempotency_records` table | `test_idempotency_key_replay_and_conflict` | P0 | Implemented & Tested |
