"""Standard data structures shared by every provider.

One normalized shape for all AI-service quota/balance monitors:

    Provider | Account | Resource | Used | Limit | Remaining | Percentage
    ResetAt | UpdatedAt | Status | Error

Rules:
- ``used`` / ``limit`` / ``remaining`` are floats in the provider's own unit
  (USD, tokens, percent-units).  ``percentage`` is always 0..100 (percent of
  the window consumed).  None means "not exposed by the data source" — never
  invent numbers.
- ``status`` is one of: ok | warning | error | unavailable.
- ``error`` holds a short human-readable reason when status != ok.
- ``meta`` carries provider-specific extras (official status strings, billing
  URLs, probe details) for CLI/JSON consumers.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class UsageRecord:
    provider: str                     # stable provider id, e.g. "opencode-go"
    account: str                      # display account, e.g. "OpenCode Go"
    resource: str                     # e.g. "5h" | "weekly" | "monthly" | "balance"
    account_id: str = "main"          # stable account id within the provider
    used: float | None = None         # consumed amount (provider unit)
    limit: float | None = None        # cap (same unit)
    remaining: float | None = None    # limit - used (same unit)
    percentage: float | None = None   # 0..100, percent of window consumed
    reset_at: datetime | None = None  # when the window/balance resets (UTC)
    updated_at: datetime = field(default_factory=utcnow)
    status: str = "ok"                # ok | warning | error | unavailable
    error: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("reset_at", "updated_at"):
            v = d.get(k)
            if isinstance(v, datetime):
                d[k] = v.isoformat()
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


@dataclass
class ProviderFailure:
    """A provider that could not produce any record at all (auth/network)."""

    provider: str
    account: str
    account_id: str = "main"
    updated_at: datetime = field(default_factory=utcnow)
    status: str = "error"
    error: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        v = d.get("updated_at")
        if isinstance(v, datetime):
            d["updated_at"] = v.isoformat()
        return d
