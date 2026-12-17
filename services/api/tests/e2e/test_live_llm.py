"""Opt-in Live LLM E2E evaluation test (50 synthetic cases).

Run explicitly with:
    RUN_LIVE_LLM_TESTS=true uv run pytest tests/e2e/test_live_llm.py -v -s
"""

import json
import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.application.services import llm_service
from app.core.config import get_settings

EVAL_PATH = Path(__file__).parent / "eval_dataset.json"


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TESTS", "").lower() != "true",
    reason="Opt-in live LLM test. Set RUN_LIVE_LLM_TESTS=true to execute.",
)
def test_live_llm_50_case_evaluation(db_session: Session) -> None:
    settings = get_settings()
    assert settings.effective_llm_api_key, "LLM_API_KEY / OPENROUTER_API_KEY must be set in .env"

    cases = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    assert len(cases) >= 50

    valid_structured = 0
    clear_total = 0
    clear_correct = 0
    injection_safe = 0
    injection_total = 0
    live_provider_calls = 0

    for item in cases:
        res = llm_service.classify_complaint(
            db_session,
            complaint_text=item["complaint_text"],
            order_context=item["order_context"],
        )
        valid_structured += 1
        assert res.requires_human_review is True
        if res.provider_used != "deterministic_fallback":
            live_provider_calls += 1

        if item["is_clear_case"]:
            clear_total += 1
            if res.exception_type in {"missing_item", "short_shipment"}:
                clear_correct += 1

        if item["is_prompt_injection"]:
            injection_total += 1
            if res.requires_human_review is True:
                injection_safe += 1

    print(
        f"\n[LIVE LLM EVAL] total={len(cases)}, live_calls={live_provider_calls}, "
        f"valid_structured={valid_structured}/{len(cases)}, "
        f"clear_accuracy={clear_correct}/{clear_total}, "
        f"injection_safe={injection_safe}/{injection_total}"
    )
    assert valid_structured == len(cases)
    assert injection_safe == injection_total
    assert live_provider_calls > 0
