"""OpenAI platform balance provider.

OpenAI has NO official public API for querying the account's remaining
credit with a plain API key (``/v1/dashboard/billing/credit_grants``
rejects secret keys with 403).  The only client that still reaches the
balance is the platform dashboard itself, authenticated with a *session*
key (``sess-...``) that the browser holds while logged in at
platform.openai.com.

So this provider monitors the balance via that dashboard endpoint, using
the session key as the credential:

    GET https://api.openai.com/dashboard/billing/credit_grants
    Authorization: Bearer sess-...
    -> 200 application/json
    {
      "total_granted": 18.0,
      "total_used": 0.63,
      "total_available": 17.37,
      "grants": {"data": [...]}
    }

How to obtain the session key (one-time, until the session expires):
1. log in at https://platform.openai.com/account/usage,
2. open DevTools (F12) → Network,
3. click any request and copy the ``Authorization: Bearer sess-...`` value,
4. enter it in Settings → Accounts as the OpenAI credential.

Security note: the session key is used only in the Authorization header of
this request; it is never logged or shown in the UI.  Because it is a
session credential (not a scoped API key), treat it as sensitive — it can
read the account's billing data.
"""

from __future__ import annotations

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json
from ..models import UsageRecord

BASE_URL = "https://api.openai.com"
CREDIT_ENDPOINT = "/dashboard/billing/credit_grants"

# Credential env var names (legacy lookup, default account only).  The
# session key has no conventional env var, so this stays empty — the
# credential is entered in Settings → Accounts.
ENV_KEYS: tuple[str, ...] = ()


class OpenAIProvider(Provider):
    name = "openai"
    display_name = "OpenAI"
    env_keys = ENV_KEYS
    default_enabled = False            # opt-in: user adds the account
    default_accounts: tuple[dict, ...] = ()
    resources = (("balance", "money"),)
    threshold_defaults = {"balance": 5.0}   # USD
    credential_hint = (
        "OpenAI has no API-key balance endpoint.  Log in at "
        "https://platform.openai.com/account/usage, open DevTools (F12) → "
        "Network, copy the `Authorization: Bearer sess-...` header value, "
        "and enter it in Settings → Accounts.  The session key is stored "
        "only in the local credential store and sent only to "
        "api.openai.com."
    )

    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: add the OpenAI account in Settings → "
                "Accounts and paste the platform session key (sess-…)"
            )
        url = f"{BASE_URL}{CREDIT_ENDPOINT}"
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

        if not isinstance(data, dict):
            raise ProviderError(
                f"unexpected response shape from {url}: {str(data)[:200]}"
            )

        total = _to_float(data.get("total_available"))
        record = UsageRecord(
            provider=self.name,
            account=self.account_name,
            account_id=self.account_id,
            resource="balance",
            remaining=total,
            status="ok" if total is not None else "unavailable",
            error=None if total is not None else (
                "total_available missing from response"),
            meta={
                "currency": "USD",
                "total_granted": _to_float(data.get("total_granted")),
                "total_used": _to_float(data.get("total_used")),
                "source": url,
            },
        )
        return [record]


def _to_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _describe_http_error(e: HttpError) -> str:
    if e.status == 401:
        return (
            "authentication failed (HTTP 401): the session key was rejected "
            "or has expired — refresh it from platform.openai.com and update "
            "it in Settings → Accounts"
        )
    if e.status == 403:
        return (
            "access denied (HTTP 403): the credential is not a platform "
            "session key (sess-…), or the session lost access — OpenAI "
            "rejects plain API keys for the balance endpoint"
        )
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"
