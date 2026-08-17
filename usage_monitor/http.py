"""Minimal, dependency-free HTTP client with timeout / retry / backoff / jitter.

Retry parameters mirror what the official OpenCode CLI uses for its relays
(discovered in the opencode-ai binary): initial delay 2s, backoff factor 2,
jitter 0.25, cap 30s, up to 5 retries, retryable statuses
429/500/502/503/504/524 plus transport errors.  Honours ``Retry-After``
headers on 429/503.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
from typing import Any, Callable

RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504, 524})

DEFAULT_UA = (
    "AIUsageMonitor/0.1 (usage monitor; +https://github.com/opencode)"
)


class HttpError(Exception):
    """A non-success HTTP response (after retries)."""

    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} from {url}")
        self.status = status
        self.body = body
        self.url = url


class HttpTimeout(Exception):
    pass


def _parse_json_body(body: str, url: str) -> Any:
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON from {url}: {e}") from e


def http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
    backoff_base: float = 2.0,
    backoff_jitter: float = 0.25,
    max_backoff: float = 30.0,
    retryable_statuses: frozenset[int] = RETRYABLE_STATUSES,
    is_retryable_error: Callable[[Exception], bool] | None = None,
) -> tuple[int, dict[str, str], str]:
    """Perform an HTTP request with retries. Returns (status, headers, body).

    Raises HttpError for final non-success statuses (after retries),
    HttpTimeout for repeated timeouts, and propagates urllib errors for
    connection-level failures that are not retryable.
    """
    hdrs = {"User-Agent": DEFAULT_UA, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)

    attempt = 0
    last_exc: Exception | None = None
    while True:
        attempt += 1
        req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                text = raw.decode("utf-8", errors="replace")
                return resp.status, dict(resp.headers), text
        except urllib.error.HTTPError as e:
            raw = e.read()
            text = raw.decode("utf-8", errors="replace")
            if e.code in retryable_statuses and attempt <= max_retries:
                delay = _retry_delay(e.code, e.headers, attempt, backoff_base,
                                     backoff_jitter, max_backoff)
                time.sleep(delay)
                last_exc = HttpError(e.code, text, url)
                continue
            raise HttpError(e.code, text, url) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            retryable = is_retryable_error(e) if is_retryable_error else True
            if retryable and attempt <= max_retries:
                delay = min(backoff_base ** attempt, max_backoff) * (
                    1 + backoff_jitter * random.random()
                )
                time.sleep(delay)
                last_exc = e
                continue
            if isinstance(e, TimeoutError):
                raise HttpTimeout(str(e)) from e
            raise
    raise last_exc  # pragma: no cover - unreachable


def _retry_delay(
    status: int,
    headers: Any,
    attempt: int,
    backoff_base: float,
    backoff_jitter: float,
    max_backoff: float,
) -> float:
    ra = headers.get("Retry-After") if headers else None
    if ra is not None:
        try:
            return min(float(ra), max_backoff)
        except (TypeError, ValueError):
            pass
    return min(backoff_base ** attempt, max_backoff) * (
        1 + backoff_jitter * random.random()
    )


def http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
    backoff_base: float = 2.0,
    backoff_jitter: float = 0.25,
    max_backoff: float = 30.0,
) -> Any:
    status, _, body = http_request(
        url,
        method="GET",
        headers=headers,
        timeout=timeout,
        max_retries=max_retries,
        backoff_base=backoff_base,
        backoff_jitter=backoff_jitter,
        max_backoff=max_backoff,
    )
    if not (200 <= status < 300):
        raise HttpError(status, body, url)
    return _parse_json_body(body, url)


def http_post_json(
    url: str,
    payload: dict,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
    backoff_base: float = 2.0,
    backoff_jitter: float = 0.25,
    max_backoff: float = 30.0,
    retryable_statuses: frozenset[int] = RETRYABLE_STATUSES,
) -> tuple[int, Any]:
    """POST JSON, return (status, parsed-or-raw body). Does NOT raise on 4xx:
    providers need to inspect auth/credits error bodies themselves."""
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    try:
        status, _, body = http_request(
            url,
            method="POST",
            headers=hdrs,
            body=json.dumps(payload).encode("utf-8"),
            timeout=timeout,
            max_retries=max_retries,
            backoff_base=backoff_base,
            backoff_jitter=backoff_jitter,
            max_backoff=max_backoff,
            retryable_statuses=retryable_statuses,
        )
    except HttpError as e:
        # Non-retryable final status: hand the raw body to the caller.
        return e.status, e.body
    try:
        return status, json.loads(body)
    except json.JSONDecodeError:
        return status, body
