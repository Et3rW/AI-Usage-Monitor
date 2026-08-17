"""Moonshot (Kimi) balance provider.

Official documented endpoint (platform.moonshot.cn developer docs,
"获取账户余额" / Get account balance):

    GET https://api.moonshot.cn/v1/users/me/balance
    Authorization: Bearer $MOONSHOT_API_KEY
    -> 200 application/json
    {
      "data": {
        "available_balance": 100.00,   // 可用余额 (CNY, spendable)
        "voucher_balance": 0.00,       // 赠送/体验金余额
        "cash_balance": 100.00         // 现金余额
      }
    }

The API exposes the remaining monetary balance, so this provider reports
``remaining`` = available_balance (no limit/percentage — a balance is not a
quota window).  ``meta`` carries the per-part breakdown.
"""

from __future__ import annotations

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json
from ..models import UsageRecord

BASE_URL = "https://api.moonshot.cn/v1"

# API key created at https://platform.moonshot.cn/console/api-keys.
ENV_KEYS = ("MOONSHOT_API_KEY", "KIMI_API_KEY")


class MoonshotProvider(Provider):
    name = "moonshot"
    display_name = "Moonshot (Kimi)"
    env_keys = ENV_KEYS
    default_enabled = False            # opt-in: user adds the account
    default_accounts: tuple[dict, ...] = ()
    resources = (("balance", "money"),)
    threshold_defaults = {"balance": 10.0}   # CNY
    credential_hint = (
        "Create an API key at https://platform.moonshot.cn/console/api-keys, "
        "then enter it in Settings → Accounts (or set MOONSHOT_API_KEY in "
        "your environment).  The key is stored only in the local credential "
        "store and sent only to api.moonshot.cn."
    )

    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: set MOONSHOT_API_KEY or add the "
                "account in Settings → Accounts"
            )
        url = f"{BASE_URL}/users/me/balance"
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

        available = _to_float(info.get("available_balance"))
        record = UsageRecord(
            provider=self.name,
            account=self.account_name,
            account_id=self.account_id,
            resource="balance",
            remaining=available,
            status="ok" if available is not None else "unavailable",
            error=None if available is not None else (
                "available_balance missing from response"),
            meta={
                "currency": "CNY",
                "voucher_balance": _to_float(info.get("voucher_balance")),
                "cash_balance": _to_float(info.get("cash_balance")),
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
    if e.status in (401, 403):
        return (
            f"authentication failed (HTTP {e.status}): API key rejected — "
            "check the key in Settings → Accounts"
        )
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"
