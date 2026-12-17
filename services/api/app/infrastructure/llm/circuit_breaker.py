"""Thread-safe circuit breaker and concurrency/budget guardrails for LLM calls."""

import time
from dataclasses import dataclass, field
from threading import Lock, Semaphore


@dataclass
class CircuitBreaker:
    """Simple 3-state circuit breaker (closed -> open -> half_open)."""

    failure_threshold: int = 3
    recovery_timeout_seconds: float = 30.0
    _failure_count: int = 0
    _opened_at: float | None = None
    _lock: Lock = field(default_factory=Lock)

    def allow_request(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return True
            if (time.monotonic() - self._opened_at) >= self.recovery_timeout_seconds:
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failure_count = 0
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            if self._failure_count >= self.failure_threshold:
                self._opened_at = time.monotonic()

    @property
    def state(self) -> str:
        with self._lock:
            if self._opened_at is None:
                return "closed"
            if (time.monotonic() - self._opened_at) >= self.recovery_timeout_seconds:
                return "half_open"
            return "open"


llm_circuit_breaker = CircuitBreaker()
llm_concurrency_semaphore = Semaphore(5)
