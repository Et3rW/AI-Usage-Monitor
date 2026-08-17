"""DeepSeek balance provider.

Official, documented endpoint (api-docs.deepseek.com "Get User Balance"):

    GET https://api.deepseek.com/user/balance
    Authorization: Bearer $DEEPSEEK_API_KEY
    -> 200 application/json
    {
      "is_available": true,
      "balance_infos": [
        {"currency": "CNY", "total_balance": "110.00",
         "granted_balance": "10.00", "topped_up_balance": "100.00"}
      ]
    }

The API exposes the remaining monetary balance per currency, so this
provider reports ``remaining`` = total_balance (no limit/percentage — a
balance is not a quota window).  ``meta`` carries the per-currency detail.

Security note: the API key is used only in the Authorization header of this
request; it is never logged or shown in the UI.
"""

from __future__ import annotations

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json
from ..models import UsageRecord

BASE_URL = "https://api.deepseek.com"

# Official DeepSeek platform API key (platform.deepseek.com → API keys).
ENV_KEYS = ("DEEPSEEK_API_KEY", "DEEPSEEK_KEY")


class DeepSeekProvider(Provider):
    name = "deepseek"
    display_name = "DeepSeek"
    env_keys = ENV_KEYS
    default_enabled = False            # opt-in: user adds the account
    default_accounts: tuple[dict, ...] = ()
    resources = (("balance", "money"),)
    threshold_defaults = {"balance": 10.0}   # CNY
    credential_hint = (
        "Create an API key at https://platform.deepseek.com → API Keys, "
        "then enter it in Settings → Accounts (or set DEEPSEEK_API_KEY in "
        "your environment).  The key is stored only in the local credential "
        "store and sent only to api.deepseek.com."
    )

    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: set DEEPSEEK_API_KEY or add the account "
                "in Settings → Accounts"
            )
        url = f"{BASE_URL}/user/balance"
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

        infos = data.get("balance_infos") if isinstance(data, dict) else None
        if not isinstance(infos, list) or not infos:
            raise ProviderError(
                f"unexpected response shape from {url}: {str(data)[:200]}"
            )

        records: list[UsageRecord] = []
        for info in infos:
            if not isinstance(info, dict):
                continue
            currency = str(info.get("currency", "CNY"))
            total = _to_float(info.get("total_balance"))
            record = UsageRecord(
                provider=self.name,
                account=self.account_name,
                account_id=self.account_id,
                resource="balance",
                remaining=total,
                status="ok" if total is not None else "unavailable",
                error=None if total is not None else (
                    "total_balance missing from response"),
                meta={
                    "currency": currency,
                    "granted_balance": _to_float(info.get("granted_balance")),
                    "topped_up_balance": _to_float(
                        info.get("topped_up_balance")),
                    "is_available": bool(data.get("is_available")),
                    "source": url,
                },
            )
            records.append(record)
        if not records:
            raise ProviderError(
                f"no balance_infos parsed from {url}: {str(data)[:200]}"
            )
        return records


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
    if e.status == 402:
        return "insufficient balance (HTTP 402): the DeepSeek account has no credit left"
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"
