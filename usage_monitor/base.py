"""Provider base class.

Deliberately NOT over-abstracted: a provider supplies a small set of
declarative attributes (name, env var names, endpoint, TTL, retry settings)
and implements exactly one method — ``fetch()`` — returning normalized
``UsageRecord``s.  The base class adds, uniformly:

- account handling: one Provider instance per (provider, account); the
  instance knows its ``account_id`` and display ``account_name`` and resolves
  credentials per account (see usage_monitor.credentials),
- credential lookup (account key env var → app credential store → legacy
  env var / local env file for the default account),
- timeout + retry + backoff (via usage_monitor.http),
- rate limiting between real network calls (per provider+account),
- TTL caching of results (per provider+account),
- graceful failure: any exception inside ``fetch()`` is converted into a
  ``ProviderFailure`` instead of propagating.

A provider failure never affects other providers (the Monitor runs each
provider in isolation).
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from typing import Any

from .cache import TTLCache, get_rate_limiter
from .models import ProviderFailure, UsageRecord

log = logging.getLogger(__name__)


class ProviderError(Exception):
    """Raised by providers for expected failure modes (auth, quota, ...)."""


class Provider(ABC):
    # -- declarative configuration -------------------------------------
    name: str = "provider"
    display_name: str = "Provider"
    # Credential env var names (legacy lookup, default account only),
    # tried in order; the first non-empty wins.
    env_keys: tuple[str, ...] = ()
    # Default TTL (seconds) for cached results; 0 disables caching.
    cache_ttl: float = 300.0
    # Minimum interval (seconds) between live network calls.
    min_interval: float = 60.0
    # HTTP settings (mirror the official OpenCode CLI retry policy).
    timeout: float = 15.0
    max_retries: int = 3
    backoff_base: float = 2.0
    backoff_jitter: float = 0.25
    max_backoff: float = 30.0

    # GUI / settings metadata.
    default_enabled: bool = True          # shown/connected by default
    default_accounts: tuple[dict, ...] = (  # accounts when settings has none
        {"id": "main", "name": None, "enabled": True},
    )
    resources: tuple[tuple[str, str], ...] = ()  # (resource, kind) kind:
    #   "percent" — consumed-percent window (Go style)
    #   "money"   — remaining balance in a currency (DeepSeek style)
    #   "state"   — boolean-ish state (Zen balance)
    threshold_defaults: dict[str, float] = {}  # resource -> default alert value
    credential_hint: str = ""             # where to obtain the credential

    def __init__(self, config: dict[str, Any] | None = None,
                 account_id: str = "main", account_name: str | None = None):
        self.config = config or {}
        cfg = self.config.get(self.name, {}) if isinstance(self.config, dict) else {}
        self._cfg = cfg if isinstance(cfg, dict) else {}
        self.timeout = float(self._cfg.get("timeout", self.timeout))
        self.max_retries = int(self._cfg.get("max_retries", self.max_retries))
        self.cache_ttl = float(self._cfg.get("cache_ttl", self.cache_ttl))
        self.min_interval = float(self._cfg.get("min_interval", self.min_interval))
        self.account_id = str(account_id or "main")
        self.account_name = account_name or self.display_name
        self._cache = TTLCache[list](self.cache_ttl if self.cache_ttl > 0 else None)
        self._limiter = get_rate_limiter(f"{self.name}:{self.account_id}")

    # -- credentials ----------------------------------------------------
    def credential_key(self) -> str:
        """Canonical credential key: AUM_<PROVIDER>_<ACCOUNT>_KEY."""
        pid = self.name.upper().replace("-", "_")
        aid = self.account_id.upper().replace("-", "_")
        return f"AUM_{pid}_{aid}_KEY"

    def get_credential(self) -> str | None:
        """First non-empty credential for this account:
        1. env var AUM_<PROVIDER>_<ACCOUNT>_KEY
        2. app credential store (same key)
        3. legacy env vars / env files — default account only."""
        key = self.credential_key()
        value = os.environ.get(key)
        if value:
            return value
        from .credentials import lookup_credential_store

        value = lookup_credential_store(key)
        if value:
            log.debug("%s[%s]: credential from app store (%s)",
                      self.name, self.account_id, key)
            return value
        if self.account_id == "main":
            for legacy_key in self.env_keys:
                value = os.environ.get(legacy_key)
                if value:
                    return value
            from .credentials import lookup_env_file

            for legacy_key in self.env_keys:
                value = lookup_env_file(legacy_key)
                if value:
                    log.debug("%s[%s]: credential from local env file (%s)",
                              self.name, self.account_id, legacy_key)
                    return value
        return None

    # -- the one method providers implement -----------------------------
    @abstractmethod
    def fetch(self) -> list[UsageRecord]:
        """Fetch and normalize usage/balance. May raise ProviderError."""

    # -- framework plumbing ---------------------------------------------
    def run(self) -> list[UsageRecord] | ProviderFailure:
        """Cached, rate-limited, failure-isolated entry point."""
        cache_key = f"{self.name}:{self.account_id}:records"
        cached = self._cache.get(cache_key)
        if cached is not None:
            log.debug("%s[%s]: cache hit", self.name, self.account_id)
            return cached
        self._limiter.wait(self.name, self.min_interval)
        try:
            records = self.fetch()
            if not isinstance(records, list):
                raise ProviderError(
                    f"{self.name}.fetch() must return a list, got "
                    f"{type(records).__name__}"
                )
            self._cache.set(cache_key, records)
            return records
        except ProviderError as e:
            log.warning("%s[%s]: provider error: %s", self.name,
                        self.account_id, e)
            return ProviderFailure(
                provider=self.name, account=self.account_name,
                account_id=self.account_id, error=str(e)
            )
        except Exception as e:  # noqa: BLE001 - graceful failure contract
            log.exception("%s[%s]: unexpected failure", self.name,
                          self.account_id)
            return ProviderFailure(
                provider=self.name, account=self.account_name,
                account_id=self.account_id,
                error=f"{type(e).__name__}: {e}",
            )
