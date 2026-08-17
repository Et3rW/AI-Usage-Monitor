"""Tiny TTL cache (in-memory) plus per-provider rate limiting.

Phase-1 scope: in-memory only.  A file-backed cache can be added later
without touching providers (the Provider base calls ``self._cache``).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Generic, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    """Thread-safe TTL cache.  ttl=None disables caching (always miss)."""

    def __init__(self, ttl: float | None = None):
        self._ttl = ttl
        self._data: dict[str, tuple[float, T]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> T | None:
        if self._ttl is None:
            return None
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            expires, value = hit
            if time.monotonic() >= expires:
                del self._data[key]
                return None
            return value

    def set(self, key: str, value: T) -> None:
        if self._ttl is None:
            return
        with self._lock:
            self._data[key] = (time.monotonic() + self._ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class RateLimiter:
    """Enforce a minimum interval between real network calls per provider."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, key: str, min_interval: float) -> None:
        if min_interval <= 0:
            return
        with self._lock:
            last = self._last.get(key, 0.0)
            wait = last + min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last[key] = time.monotonic()

    def throttle_if_needed(self, key: str, min_interval: float) -> None:
        self.wait(key, min_interval)


# Shared singletons so all providers of the same name share one limiter.
_RATE_LIMITERS: dict[str, RateLimiter] = {}
_RATE_LOCK = threading.Lock()


def get_rate_limiter(name: str) -> RateLimiter:
    with _RATE_LOCK:
        limiter = _RATE_LIMITERS.get(name)
        if limiter is None:
            limiter = RateLimiter()
            _RATE_LIMITERS[name] = limiter
        return limiter


def clear_rate_limiters() -> None:
    """Forget every rate limiter's last-call timestamp.

    Test / harness hook: lets a new Monitor instance (new providers) run
    immediately instead of waiting out the per-provider min interval that a
    previous provider set recorded in the process-global limiter.
    """
    with _RATE_LOCK:
        _RATE_LIMITERS.clear()
