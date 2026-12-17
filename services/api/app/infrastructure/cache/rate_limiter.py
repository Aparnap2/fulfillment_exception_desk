"""Atomic Redis Lua rate limiter with bounded in-memory fallback."""

import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock

from redis.exceptions import RedisError

from app.core.exceptions import RateLimitError
from app.core.logging import get_logger
from app.infrastructure.cache.redis_cache import cache_backend

logger = get_logger(__name__)

# Atomic fixed-window counter in Redis
_RATE_LIMIT_LUA = """
local current = redis.call("INCR", KEYS[1])
if current == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call("TTL", KEYS[1])
return {current, ttl}
"""


@dataclass
class RateLimitMetrics:
    allowed: int = 0
    blocked: int = 0
    fallback_used: int = 0


rate_limit_metrics = RateLimitMetrics()


@dataclass
class RateLimiter:
    """Concurrency-safe rate limiter backed by Redis Lua with bounded local fallback."""

    _local_buckets: dict[str, deque[float]] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)

    def check(self, *, scope: str, identifier: str, limit: int, window_seconds: int = 60) -> None:
        key = f"fed:rl:{scope}:{identifier}"
        try:
            client = cache_backend._get_client()
            result = client.eval(_RATE_LIMIT_LUA, 1, key, str(window_seconds))
            count = int(result[0])  # type: ignore[index]
            ttl = max(1, int(result[1]))  # type: ignore[index]
            if count > limit:
                rate_limit_metrics.blocked += 1
                raise RateLimitError(retry_after=ttl, message=f"Rate limit exceeded for {scope}.")
            rate_limit_metrics.allowed += 1
            return
        except RateLimitError:
            raise
        except (RedisError, OSError) as exc:
            # Degraded bounded fallback: never silently allow unlimited login/LLM traffic
            rate_limit_metrics.fallback_used += 1
            logger.warning("rate_limit_redis_fallback", scope=scope, error=str(exc))
            self._check_local_fallback(key, limit=limit, window_seconds=window_seconds, scope=scope)

    def _check_local_fallback(
        self, key: str, *, limit: int, window_seconds: int, scope: str
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._local_buckets.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                rate_limit_metrics.blocked += 1
                raise RateLimitError(
                    retry_after=window_seconds,
                    message=f"Rate limit exceeded for {scope} (degraded mode).",
                )
            bucket.append(now)
            rate_limit_metrics.allowed += 1


rate_limiter = RateLimiter()
