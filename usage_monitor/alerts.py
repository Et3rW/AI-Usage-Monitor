"""Quota/balance alert engine.

Runs after every refresh: compares each UsageRecord against the user's
thresholds (settings.thresholds, keyed ``provider.resource``) and emits a
Windows desktop notification per crossing.

Anti-pester rules (the user must never be spammed while a quota stays low):
- one notification per (provider, account, resource) at a time;
- re-notification for the same item only after ``alert_cooldown_minutes``
  AND when the value got meaningfully worse (>= 1 unit) since the last
  notification;
- recovery (value back above the threshold) resets the item, so the next
  crossing alerts again;
- records with status error/unavailable never alert — "can't fetch" must
  never be shown as "balance is low".

Threshold semantics per resource kind (see providers registry):
- percent: alert when the *remaining* percent is <= threshold
  (e.g. Go 5h: "remaining 15% < 20%"),
- money:   alert when the remaining balance is <= threshold (e.g. DeepSeek
  CNY),
- state:   alert when the official state turns insufficient (Zen; the API
  exposes no number, threshold is advisory).
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

log = logging.getLogger(__name__)

_NOTIFY = Callable[[str, str], None]

# A state key never has a numeric value; track it separately.
_INSUFFICIENT = object()


class AlertEngine:
    def __init__(self, notify: _NOTIFY | None = None):
        self._notify = notify
        self._state: dict[str, dict] = {}   # key -> {"value", "at", "active"}
        self._kinds: dict[str, str] = {}    # "provider.resource" -> kind

    # -- public API ------------------------------------------------------
    def check(self, snapshot: dict, settings) -> list[dict]:
        """Evaluate one snapshot against settings thresholds.  Returns the
        alerts emitted this run (also emitted through the notify callback)."""
        if not settings or not settings.alerts_enabled:
            return []
        cooldown = settings.alert_cooldown_minutes * 60.0
        emitted: list[dict] = []
        for record in snapshot.get("records", []):
            if record.get("status") in ("error", "unavailable"):
                continue
            # per-item switch: the user may disable a single alert item
            # (e.g. "monthly") while keeping the rest active
            if not settings.alert_item_enabled(
                    str(record.get("provider", "")),
                    str(record.get("resource", ""))):
                continue
            alert = self._evaluate(record, settings, cooldown)
            if alert is not None:
                emitted.append(alert)
                self._deliver(alert)
        return emitted

    def reset(self) -> None:
        """Forget all alert state (used when thresholds change)."""
        self._state.clear()

    def active_alerts(self) -> list[dict]:
        """Currently-alerting items (stays populated until recovery).

        Read-only view of the anti-pester state, exposed for the REST API /
        headless consumers: one entry per (provider, account, resource) that
        is below its threshold right now.
        """
        out: list[dict] = []
        for key, state in self._state.items():
            if not state.get("active"):
                continue
            provider, account_id, resource = key.split(":", 2)
            value = state.get("value")
            out.append({
                "provider": provider,
                "account_id": account_id,
                "resource": resource,
                "value": None if value is _INSUFFICIENT else value,
                "kind": "state" if value is _INSUFFICIENT else "numeric",
            })
        out.sort(key=lambda a: (a["provider"], a["account_id"], a["resource"]))
        return out

    # -- internals -------------------------------------------------------
    def _evaluate(self, record: dict, settings, cooldown: float) -> dict | None:
        provider = str(record.get("provider", ""))
        account_id = str(record.get("account_id", "main"))
        resource = str(record.get("resource", ""))
        account = str(record.get("account", provider))
        key = f"{provider}:{account_id}:{resource}"
        threshold = settings.threshold(provider, resource)
        kind = self._kind_for(provider, resource, record)

        if threshold is None:
            self._state.pop(key, None)
            return None

        value, below = self._crossing(kind, record, threshold)
        if not below:
            if key in self._state:
                log.debug("alert reset: %s recovered", key)
            self._state.pop(key, None)
            return None

        title = "AI Usage Monitor"
        message = _build_message(kind, provider, account, account_id,
                                 resource, record, threshold, value)
        alert = {
            "provider": provider, "account_id": account_id,
            "resource": resource, "title": title, "message": message,
        }

        state = self._state.get(key)
        now = time.monotonic()
        if state is not None and state.get("active"):
            # Already alerting: only re-alert after cooldown AND worsening.
            if now - state["at"] < cooldown:
                return None
            previous = state.get("value")
            if not _worsened(kind, value, previous):
                return None
            state["value"] = value
            state["at"] = now
            return alert
        self._state[key] = {"value": value, "at": now, "active": True}
        return alert

    def _crossing(self, kind: str, record: dict,
                  threshold: float) -> tuple[Any, bool]:
        if kind == "percent":
            pct = record.get("percentage")
            try:
                used = float(pct)
            except (TypeError, ValueError):
                return None, False
            remaining = 100.0 - used
            return remaining, remaining <= threshold
        if kind == "money":
            remaining = record.get("remaining")
            try:
                remaining = float(remaining)
            except (TypeError, ValueError):
                return None, False
            return remaining, remaining <= threshold
        # state
        meta = record.get("meta") or {}
        if meta.get("balance_state") == "insufficient":
            return _INSUFFICIENT, True
        return None, False

    def _kind_for(self, provider: str, resource: str, record: dict) -> str:
        key = f"{provider}.{resource}"
        kind = self._kinds.get(key)
        if kind is None:
            info = _provider_info().get(provider, {})
            for r, k in info.get("resources", []):
                if r == resource:
                    kind = k
                    break
            if kind is None:
                if record.get("percentage") is not None:
                    kind = "percent"
                elif (record.get("meta") or {}).get("balance_state"):
                    kind = "state"
                elif record.get("remaining") is not None:
                    kind = "money"
                else:
                    kind = "percent"
            self._kinds[key] = kind
        return kind

    def _deliver(self, alert: dict) -> None:
        log.info("ALERT %s/%s: %s", alert["provider"],
                 alert.get("account_id", "main"), alert["message"])
        if self._notify is not None:
            try:
                self._notify(alert["title"], alert["message"])
            except Exception as e:  # noqa: BLE001 - notifications are best-effort
                log.warning("alert notification failed: %s", e)


def _worsened(kind: str, value, previous) -> bool:
    if kind == "state":
        return previous is not _INSUFFICIENT
    try:
        return float(value) < float(previous) - 1.0
    except (TypeError, ValueError):
        return True


def _provider_info() -> dict[str, dict]:
    from .providers import provider_info

    return provider_info()


def _resource_label(resource: str) -> str:
    return {
        "5h": "5h",
        "daily": "Daily",
        "weekly": "Weekly",
        "monthly": "Monthly",
        "primary": "Primary",
        "secondary": "Secondary",
        "credits": "Credits",
        "balance": "balance",
    }.get(resource, resource)


def _build_message(kind: str, provider: str, account: str, account_id: str,
                   resource: str, record: dict, threshold: float,
                   value) -> str:
    suffix = f" ({account_id})" if account_id != "main" else ""
    who = f"{account}{suffix}"
    label = _resource_label(resource)
    if kind == "percent":
        try:
            remaining = float(value)
            return (
                f"{who} {label} quota remaining {remaining:.0f}%, "
                f"below your alert threshold of {threshold:.0f}%"
            )
        except (TypeError, ValueError):  # pragma: no cover - defensive
            pass
    if kind == "money":
        try:
            remaining = float(value)
            currency = (record.get("meta") or {}).get("currency", "CNY")
            return (
                f"{who} {label} remaining {currency} {remaining:.2f}, "
                f"below your alert threshold of {currency} {threshold:.2f}"
            )
        except (TypeError, ValueError):  # pragma: no cover - defensive
            pass
    return f"{who} {label} is insufficient — please top up"
