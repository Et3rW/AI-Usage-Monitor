"""OpenCode Zen balance provider.

Recon findings (verified 2026-08-15, see recon/EVIDENCE.md):

- The Zen relay ``https://opencode.ai/zen/v1`` is an OpenAI-compatible
  gateway.  ``GET /v1/models`` is PUBLIC (works without any key) and does
  NOT carry balance information.
- There is NO public endpoint exposing the monetary balance.  The billing
  dashboards (``https://opencode.ai/workspace/<id>/billing`` and
  ``https://console.opencode.ai``) require an OAuth browser session.
- The relay's chat endpoint is the authoritative, key-authenticated
  entitlement checkpoint:
      POST https://opencode.ai/zen/v1/chat/completions
      Authorization: Bearer $OPENCODE_API_KEY
      {model, messages, max_tokens: 1}
  Responses:
      2xx  -> key valid AND balance > 0
      401  {"type":"error","error":{"type":"AuthError",
             "message":"Invalid API key."}}          -> key invalid
      401  {"type":"error","error":{"type":"CreditsError",
             "message":"Insufficient balance. Manage your billing here:
             https://opencode.ai/workspace/<id>/billing"}} -> balance <= 0

So this provider reports the balance STATE truthfully: "positive (exact
amount not exposed by the official API)" or "insufficient (≈ $0.00)".
The probe is a minimal request (max_tokens=1, cheapest model) and is run at
most once per ``balance_probe_interval`` (default 6h) to keep cost and
noise negligible.  It can be disabled with ``balance_probe: false``.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from ..base import Provider, ProviderError
from ..cache import TTLCache
from ..http import http_get_json, http_post_json
from ..models import UsageRecord

log = logging.getLogger(__name__)

BASE_URL = "https://opencode.ai/zen/v1"
ENV_KEYS = ("OPENCODE_API_KEY", "OPENCODE_ZEN_API_KEY")

# Fallback cheap model if the public model list cannot be fetched.
_FALLBACK_MODELS = ("gpt-5.6-mini", "gemini-3.6-flash", "gemini-3-flash")


class OpenCodeZenProvider(Provider):
    name = "opencode-zen"
    display_name = "OpenCode Zen"
    env_keys = ENV_KEYS
    resources = (("balance", "state"),)
    # A threshold of 0 means: alert as soon as the official API reports the
    # balance as insufficient (the API does not expose exact amounts).
    threshold_defaults = {"balance": 0.0}
    credential_hint = (
        "Set OPENCODE_API_KEY (or OPENCODE_ZEN_API_KEY) in your environment, "
        "or enter your Zen API key in Settings → Accounts.  The relay key is "
        "the same one the OpenCode CLI uses."
    )

    def __init__(self, config: dict | None = None,
                 account_id: str = "main", account_name: str | None = None):
        super().__init__(config, account_id=account_id,
                         account_name=account_name)
        probe_interval = float(self._cfg.get("balance_probe_interval", 21600))
        self._probe_cache = TTLCache[dict](probe_interval if probe_interval > 0 else None)
        self._model_cache = TTLCache[list](3600.0)

    # -- public API -----------------------------------------------------
    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: set OPENCODE_API_KEY or OPENCODE_ZEN_API_KEY"
            )
        if not self._balance_probe_enabled():
            return [self._record(
                status="unavailable",
                error="balance probe disabled by config (balance_probe: false)",
                meta={"balance_state": "unknown"},
            )]

        cached = self._probe_cache.get("balance_probe")
        if cached is not None:
            log.debug("%s: balance probe cache hit", self.name)
            return [self._record(**cached)]

        state = self._probe_balance(key)
        self._probe_cache.set("balance_probe", state)
        return [self._record(**state)]

    # -- internals ------------------------------------------------------
    def _balance_probe_enabled(self) -> bool:
        value = self._cfg.get("balance_probe", True)
        return not (isinstance(value, str) and value.lower() in ("false", "0", "no")) \
            and bool(value)

    def _cheapest_model(self, key: str) -> str:
        models = self._model_cache.get("models")
        if models is None:
            try:
                data = http_get_json(
                    f"{BASE_URL}/models",
                    timeout=self.timeout,
                    max_retries=self.max_retries,
                    backoff_base=self.backoff_base,
                    backoff_jitter=self.backoff_jitter,
                    max_backoff=self.max_backoff,
                )
                models = [m.get("id") for m in data.get("data", []) if m.get("id")]
                self._model_cache.set("models", models)
            except Exception as e:  # noqa: BLE001 - models list is a nicety
                log.debug("%s: model list unavailable (%s); using fallback",
                          self.name, e)
                models = []
        for candidate in _FALLBACK_MODELS:
            if candidate in models:
                return candidate
        for model in models:
            if "mini" in model or "flash" in model:
                return model
        return models[0] if models else _FALLBACK_MODELS[0]

    def _probe_balance(self, key: str) -> dict:
        model = self._cheapest_model(key)
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
        }
        status, body = http_post_json(
            f"{BASE_URL}/chat/completions",
            payload,
            headers={"Authorization": f"Bearer {key}"},
            timeout=self.timeout,
            max_retries=self.max_retries,
            backoff_base=self.backoff_base,
            backoff_jitter=self.backoff_jitter,
            max_backoff=self.max_backoff,
        )

        if 200 <= status < 300:
            return {
                "status": "ok",
                "error": None,
                "meta": {
                    "balance_state": "positive",
                    "balance_exposure": (
                        "official API confirms balance > 0 but does not expose "
                        "the exact amount"
                    ),
                    "probe_model": model,
                    "source": f"{BASE_URL}/chat/completions",
                },
            }

        error = self._parse_error_body(status, body)
        etype = error.get("type")
        message = error.get("message", "")

        if etype == "CreditsError":
            return {
                "status": "warning",
                "error": (
                    "balance insufficient (official: "
                    f"'{message[:120]}')"
                ),
                "meta": {
                    "balance_state": "insufficient",
                    "balance": 0.0,
                    "billing_url": self._extract_billing_url(message),
                    "probe_model": model,
                    "source": f"{BASE_URL}/chat/completions",
                },
            }
        if etype == "AuthError" or status in (401, 403):
            return {
                "status": "error",
                "error": f"authentication failed (official: '{message[:120]}')",
                "meta": {"balance_state": "unknown", "probe_model": model},
            }
        return {
            "status": "error",
            "error": f"probe failed (HTTP {status}): {message[:160]}",
            "meta": {"balance_state": "unknown", "probe_model": model},
        }

    @staticmethod
    def _parse_error_body(status: int, body) -> dict:
        if isinstance(body, str):
            # http_post_json hands back the raw body string on 4xx/5xx.
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                return {"type": "", "message": body[:200]}
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                return {
                    "type": str(err.get("type", "")),
                    "message": str(err.get("message", "")),
                }
            return {"type": "", "message": json.dumps(body)[:200]}
        return {"type": "", "message": f"HTTP {status}"}

    @staticmethod
    def _extract_billing_url(message: str) -> str | None:
        for token in message.split():
            if token.startswith("https://"):
                return token
        return None

    def _record(self, **kwargs) -> UsageRecord:
        meta = dict(kwargs.pop("meta", {}))
        return UsageRecord(
            provider=self.name,
            account=self.account_name,
            account_id=self.account_id,
            resource="balance",
            used=meta.get("balance"),
            updated_at=datetime.now(timezone.utc),
            meta=meta,
            **kwargs,
        )
