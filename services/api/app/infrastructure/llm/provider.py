"""OpenAI-compatible / OpenRouter LLM provider abstraction."""

import json
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
)
from openai import RateLimitError as OpenAIRateLimitError
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMProviderError(Exception):
    """Classified LLM provider error."""

    def __init__(self, message: str, *, category: str, retryable: bool) -> None:
        super().__init__(message)
        self.message = message
        self.category = category
        self.retryable = retryable


@dataclass(frozen=True)
class LLMCallUsage:
    provider: str
    model: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: Decimal


class LLMProvider(ABC):
    """Abstract interface for structured LLM calls."""

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @abstractmethod
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_output_tokens: int,
    ) -> tuple[T, LLMCallUsage]: ...


class OpenAICompatibleLLMProvider(LLMProvider):
    """OpenAI-compatible provider (works with OpenRouter, OpenAI, etc.)."""

    def __init__(
        self,
        *,
        provider: str,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        self._provider = provider
        self._model = model
        self._max_retries = max_retries
        self._client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=0,  # We control bounded retries with jitter explicitly
        )

    @property
    def provider_name(self) -> str:
        return self._provider

    @property
    def model_name(self) -> str:
        return self._model

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_output_tokens: int,
    ) -> tuple[T, LLMCallUsage]:
        schema = response_model.model_json_schema()
        schema_instruction = (
            f"\nRespond ONLY with valid JSON matching this JSON Schema:\n{json.dumps(schema)}"
        )

        last_err: LLMProviderError | None = None
        for attempt in range(self._max_retries + 1):
            started = time.monotonic()
            try:
                completion = self._client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": system_prompt + schema_instruction},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.0,
                    max_tokens=max_output_tokens,
                    response_format={"type": "json_object"},
                )
                latency_ms = int((time.monotonic() - started) * 1000)
                content = completion.choices[0].message.content or ""
                parsed = response_model.model_validate_json(content)

                usage_obj = completion.usage
                p_tokens = int(usage_obj.prompt_tokens) if usage_obj else 0
                c_tokens = int(usage_obj.completion_tokens) if usage_obj else 0
                # Conservative estimate ($0.50 / 1M input, $1.50 / 1M output)
                cost = (
                    Decimal(p_tokens) * Decimal("0.0000005")
                    + Decimal(c_tokens) * Decimal("0.0000015")
                )
                return parsed, LLMCallUsage(
                    provider=self._provider,
                    model=self._model,
                    latency_ms=latency_ms,
                    prompt_tokens=p_tokens,
                    completion_tokens=c_tokens,
                    estimated_cost_usd=cost,
                )
            except AuthenticationError as exc:
                raise LLMProviderError(
                    "LLM authentication failed.", category="auth_error", retryable=False
                ) from exc
            except BadRequestError as exc:
                raise LLMProviderError(
                    f"LLM invalid request: {exc}", category="invalid_request", retryable=False
                ) from exc
            except OpenAIRateLimitError as exc:
                last_err = LLMProviderError(
                    "LLM provider rate limit exceeded.", category="rate_limit", retryable=True
                )
                if attempt >= self._max_retries:
                    raise last_err from exc
            except (APITimeoutError, APIConnectionError) as exc:
                last_err = LLMProviderError(
                    f"LLM network/timeout error: {exc.__class__.__name__}",
                    category="timeout_or_network",
                    retryable=True,
                )
                if attempt >= self._max_retries:
                    raise last_err from exc
            except APIStatusError as exc:
                retryable = exc.status_code >= 500
                err = LLMProviderError(
                    f"LLM HTTP {exc.status_code}", category="provider_http_error", retryable=retryable
                )
                if not retryable or attempt >= self._max_retries:
                    raise err from exc
                last_err = err
            except Exception as exc:
                raise LLMProviderError(
                    f"Invalid structured output from LLM: {exc}",
                    category="schema_validation_error",
                    retryable=False,
                ) from exc

            # Bounded exponential backoff with jitter for transient errors
            backoff = (0.4 * (2**attempt)) + random.uniform(0.05, 0.25)
            time.sleep(backoff)

        assert last_err is not None
        raise last_err
