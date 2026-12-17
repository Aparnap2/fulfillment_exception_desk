# LLM Evaluation Report — V1.1

## Evaluation Setup

- **Dataset:** `services/api/tests/e2e/eval_dataset.json` (50 synthetic cases covering clear missing-item, ambiguous complaints, multiple SKUs, prompt-injection attempts, damaged/wrong items, and non-fulfillment inquiries).
- **Opt-in Test:** `RUN_LIVE_LLM_TESTS=true uv run pytest tests/e2e/test_live_llm.py -v -s`
- **Configured Provider:** OpenRouter (`https://openrouter.ai/api/v1`), model `openrouter/free`.

## Observed Live Run Results

During the live run against `openrouter/free`:
- **16 live provider calls** were executed before manual termination due to free-tier latency (~5–10s per call).
- **Live HTTP `200 OK` responses:** Returned valid structured JSON matching `ComplaintClassificationResult`.
- **Empty/Malformed Output Handling:** When a free-tier backend returned an empty string (`input_value=''`) or truncated JSON, Pydantic schema validation rejected the response and `llm_service` cleanly routed to `deterministic_fallback` (`requires_human_review=True`), logging `schema_validation_error` without crashing or inventing evidence.
- **Automated Grounding & Prompt-Injection Tests (Always Run in CI):**
  - `test_llm_timeout_and_circuit_breaker_fallback`: **PASSED**
  - `test_llm_auth_error_does_not_open_circuit_breaker_and_falls_back`: **PASSED**
  - `test_llm_rejects_fabricated_evidence_id`: **PASSED**
  - `test_llm_rejects_unknown_sku_and_handles_prompt_injection`: **PASSED**

## Recommendation for Pilot

Before pilot launch, configure a dedicated, low-latency production model (e.g. `openai/gpt-4o-mini` or equivalent) and run the full 50-case `test_live_llm.py` suite to completion to establish baseline classification/extraction accuracy and per-case cost.
