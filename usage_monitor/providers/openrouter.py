"""OpenRouter usage provider.

Official documented endpoint (OpenRouter API reference, "Get key info"):

    GET https://openrouter.ai/api/v1/auth/key
    Authorization: Bearer $OPENROUTER_API_KEY
    -> 200 application/json
    {
      "data": {
        "label": "my key",
        "usage": 123.45,          // credits used this month
        "limit": 1000.0,          // monthly credit limit
        "is_free_tier": false,
        "rate_limit": { ... }
      }
    }

OpenRouter exposes the spent amount and the monthly limit, so this provider
reports a percent window ("credits"): used = usage, limit = limit,
remaining = limit - usage, percentage = 100 * usage / limit.  Free-tier
keys have no numeric limit (the API returns is_free_tier=true and no
limit), which is surfaced as an unavailable record with a clear error
instead of an invented number.
"""

from __future__ import annotations

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json
from ..models import UsageRecord

BASE_URL = "https://openrouter.ai/api/v1"

# API key created at https://openrouter.ai/settings/keys.
ENV_KEYS = ("OPENROUTER_API_KEY",)


class OpenRouterProvider(Provider):
    name = "openrouter"
    display_name = "OpenRouter"
    env_keys = ENV_KEYS
    default_enabled = False            # opt-in: user adds the account
    default_accounts: tuple[dict, ...] = ()
    resources = (("credits", "percent"),)
    # Alert when the remaining credits of the month drop below this percent.
    threshold_defaults = {"credits": 20.0}
    credential_hint = (
        "Create an API key at https://openrouter.ai/settings/keys, "
        "then enter it in Settings → Accounts (or set OPENROUTER_API_KEY "
        "in your environment).  The key is stored only in the local "
        "credential store and sent only to openrouter.ai."
    )

    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: set OPENROUTER_API_KEY or add the "
                "account in Settings → Accounts"
            )
        url = f"{BASE_URL}/auth/key"
        try:
            data = http_get_json(
                url,
                headers={"Authorization": f"Bearer {key}"},
                timeout=self.timeout,
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                backoff_jitter=self.backoff_jitter,
                max_backoff=self.max_backoff,
            )
        except HttpError as e:
            raise ProviderError(_describe_http_error(e)) from e

        info = data.get("data") if isinstance(data, dict) else None
        if not isinstance(info, dict):
            raise ProviderError(
                f"unexpected response shape from {url}: {str(data)[:200]}"
            )

        usage = _to_float(info.get("usage"))
        limit = _to_float(info.get("limit"))
        free_tier = bool(info.get("is_free_tier"))

        if limit is None or limit <= 0:
            return [UsageRecord(
                provider=self.name,
                account=self.account_name,
                account_id=self.account_id,
                resource="credits",
                used=usage,
                limit=None,
                remaining=None,
                percentage=None,
                status="unavailable",
                error=("no numeric credit limit exposed (free tier); "
                       "the API returns no limit value"),
                meta={
                    "is_free_tier": free_tier,
                    "usage": usage,
                    "source": url,
                },
            )]

        percentage = 100.0 * usage / limit
        remaining = max(0.0, limit - usage)
        return [UsageRecord(
            provider=self.name,
            account=self.account_name,
            account_id=self.account_id,
            resource="credits",
            used=usage,
            limit=limit,
            remaining=remaining,
            percentage=percentage,
            status="ok",
            error=None,
            meta={
                "is_free_tier": free_tier,
                "usage": usage,
                "source": url,
            },
        )]


def _to_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _describe_http_error(e: HttpError) -> str:
    if e.status in (401, 403):
        return (
            f"authentication failed (HTTP {e.status}): API key rejected — "
            "check the key in Settings → Accounts"
        )
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"
