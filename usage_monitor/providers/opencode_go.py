"""OpenCode Go usage provider.

Official data source (verified 2026-08-15, see recon/EVIDENCE.md):

    GET https://opencode.ai/zen/go/v1/usage
    Authorization: Bearer $OPENCODE_GO_API_KEY
    -> 200 application/json
    {
      "usage": {
        "rolling": {"status": "ok", "percent": 2,
                    "resetsAt": "2026-08-15T14:34:51.096Z"},
        "weekly":  {"status": "ok", "percent": 0,
                    "resetsAt": "2026-08-17T00:00:00.096Z"},
        "monthly": {"status": "ok", "percent": 0,
                    "resetsAt": "2026-09-15T09:23:28.096Z"}
      }
    }

Windows:
  rolling  — rolling ~5-hour usage window (task spec: "5h"),
             resetsAt is the end of the current 5h window
  weekly   — calendar-week window (resets Sunday 00:00 UTC)
  monthly  — subscription settlement window (resets on the billing-cycle
             anniversary, not necessarily the 1st of the month)

The API exposes only the percent consumed per window; it does NOT expose
dollar amounts or absolute limits, so ``used``/``limit``/``remaining`` are
reported in percent-units derived from the official ``percent`` field and
``percentage`` carries the official value.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json
from ..models import UsageRecord

BASE_URL = "https://opencode.ai/zen/go/v1"

# API keys used by the local Hermes agent for OpenCode Go.
ENV_KEYS = ("OPENCODE_GO_API_KEY", "OPENCODE_API_KEY")

_WINDOWS = (
    ("rolling", "5h", "rolling ~5-hour usage window"),
    ("weekly", "weekly", "calendar-week usage window"),
    ("monthly", "monthly", "subscription settlement window"),
)


def _parse_resets_at(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError, TypeError):
        return None


class OpenCodeGoProvider(Provider):
    name = "opencode-go"
    display_name = "OpenCode Go"
    env_keys = ENV_KEYS
    resources = (
        ("5h", "percent"),
        ("weekly", "percent"),
        ("monthly", "percent"),
    )
    # Alert when the remaining quota of a window drops below these percents.
    threshold_defaults = {"5h": 20.0, "weekly": 20.0, "monthly": 20.0}
    credential_hint = (
        "Set OPENCODE_GO_API_KEY (or OPENCODE_API_KEY) in your environment, "
        "or enter your Go API key in Settings → Accounts.  The key can be "
        "found in the OpenCode app under account/subscription settings."
    )

    def fetch(self) -> list[UsageRecord]:
        key = self.get_credential()
        if not key:
            raise ProviderError(
                "missing credential: set OPENCODE_GO_API_KEY or OPENCODE_API_KEY"
            )
        url = f"{BASE_URL}/usage"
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

        usage = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(usage, dict) or not usage:
            raise ProviderError(
                f"unexpected response shape from {url}: {str(data)[:200]}"
            )

        records: list[UsageRecord] = []
        for api_key, resource, desc in _WINDOWS:
            win = usage.get(api_key)
            if not isinstance(win, dict):
                records.append(UsageRecord(
                    provider=self.name,
                    account=self.account_name,
                    account_id=self.account_id,
                    resource=resource,
                    status="unavailable",
                    error=f"window '{api_key}' missing from response",
                    meta={"description": desc},
                ))
                continue
            records.append(_window_record(self, resource, desc, win))
        return records


def _window_record(provider: Provider, resource: str, desc: str,
                   win: dict) -> UsageRecord:
    status = str(win.get("status", "unknown"))
    percent = win.get("percent")
    try:
        pct = float(percent) if percent is not None else None
    except (TypeError, ValueError):
        pct = None

    rec_status = "ok"
    error = None
    if status != "ok":
        rec_status = "warning"
        error = f"official status: {status}"
    if pct is None:
        rec_status = "warning"
        error = (error + "; " if error else "") + "percent missing from response"

    # The official API gives only the consumed percent; derive used/limit/
    # remaining in percent-units so the standard shape stays populated
    # without inventing dollar figures.
    used = pct
    limit = 100.0 if pct is not None else None
    remaining = (100.0 - pct) if pct is not None else None

    return UsageRecord(
        provider=provider.name,
        account=provider.account_name,
        account_id=provider.account_id,
        resource=resource,
        used=used,
        limit=limit,
        remaining=remaining,
        percentage=pct,
        reset_at=_parse_resets_at(str(win.get("resetsAt", ""))),
        status=rec_status,
        error=error,
        meta={
            "description": desc,
            "official_status": status,
            "source": "https://opencode.ai/zen/go/v1/usage",
        },
    )


def _describe_http_error(e: HttpError) -> str:
    if e.status in (401, 403):
        return (
            f"authentication failed (HTTP {e.status}): key rejected or "
            "subscription not active"
        )
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"
