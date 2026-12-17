"""Redis cache-aside abstraction with safe bypass and stampede protection."""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

CACHE_PAYLOAD_VERSION = 1


@dataclass
class CacheMetrics:
    hits: int = 0
    misses: int = 0
    errors: int = 0
    invalidations: int = 0


cache_metrics = CacheMetrics()


class CacheBackend(ABC):
    """Cache backend abstraction."""

    @abstractmethod
    def get(self, key: str) -> Any | None:
        """Fetch cached value or None on miss/error."""

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int) -> None:
        """Store JSON-serializable value with TTL."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Invalidate a cache key."""

    @abstractmethod
    def ping(self) -> bool:
        """Check cache availability."""


@dataclass
class RedisCacheBackend(CacheBackend):
    """Disposable Redis cache-aside backend with bounded pool and safe failure bypass."""

    client: redis.Redis | None = field(default=None)
    namespace: str = "fed:v1"

    def _get_client(self) -> redis.Redis:
        if self.client is None:
            settings = get_settings()
            pool = redis.ConnectionPool.from_url(
                settings.redis_url,
                max_connections=settings.redis_max_connections,
                socket_connect_timeout=settings.redis_connect_timeout_seconds,
                socket_timeout=settings.redis_socket_timeout_seconds,
                decode_responses=True,
            )
            self.client = redis.Redis(connection_pool=pool)
        return self.client

    def _k(self, key: str) -> str:
        return f"{self.namespace}:{key}"

    def get(self, key: str) -> Any | None:
        try:
            raw = self._get_client().get(self._k(key))
            if raw is None:
                cache_metrics.misses += 1
                return None
            envelope = json.loads(str(raw))
            if not isinstance(envelope, dict) or envelope.get("v") != CACHE_PAYLOAD_VERSION:
                cache_metrics.misses += 1
                return None
            cache_metrics.hits += 1
            return envelope.get("data")
        except (RedisError, json.JSONDecodeError, OSError) as exc:
            cache_metrics.errors += 1
            logger.warning("redis_cache_get_failed", key=key, error=str(exc))
            return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        if ttl <= 0:
            return
        try:
            payload = json.dumps({"v": CACHE_PAYLOAD_VERSION, "data": value}, default=str)
            self._get_client().setex(self._k(key), ttl, payload)
        except (RedisError, TypeError, OSError) as exc:
            cache_metrics.errors += 1
            logger.warning("redis_cache_set_failed", key=key, error=str(exc))

    def delete(self, key: str) -> None:
        try:
            self._get_client().delete(self._k(key))
            cache_metrics.invalidations += 1
        except (RedisError, OSError) as exc:
            cache_metrics.errors += 1
            logger.warning("redis_cache_delete_failed", key=key, error=str(exc))

    def acquire_stampede_lock(self, key: str, ttl_seconds: int = 5) -> bool:
        """Best-effort short-lived lock to coalesce cache recomputation."""
        try:
            return bool(self._get_client().set(self._k(f"lock:{key}"), "1", nx=True, ex=ttl_seconds))
        except (RedisError, OSError):
            return True

    def release_stampede_lock(self, key: str) -> None:
        try:
            self._get_client().delete(self._k(f"lock:{key}"))
        except (RedisError, OSError):
            pass

    def ping(self) -> bool:
        try:
            return bool(self._get_client().ping())
        except (RedisError, OSError):
            return False


cache_backend = RedisCacheBackend()
