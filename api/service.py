"""Headless monitor service — the REST API's core engine.

Reuses the desktop app's backend exactly as ``UsageController`` does, minus
Tk: same config discovery, same settings store, same provider registry /
``Monitor`` concurrency contract, same snapshot shape, same alert engine.
The only additions are:

- a thread-safe ``snapshot()`` accessor for request handlers,
- a background auto-refresh loop (interval read live from settings),
- alert history (recently emitted alerts, bounded ring buffer),
- aggregate statistics for ``GET /api/statistics``,
- ``rebuild()`` after every settings change (providers take effect on the
  next refresh, like the GUI).

Credentials never appear in any snapshot / statistics / alert payload:
providers resolve them internally (env var → credential store → env file)
exactly as in the desktop app.
"""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from usage_monitor.alerts import AlertEngine
from usage_monitor.config import load_config
from usage_monitor.gui.controller import (
    empty_snapshot,
    make_snapshot,
    provider_meta_from_config,
)
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.monitor import Monitor
from usage_monitor.providers import build_providers, provider_info
from usage_monitor.settings import AppSettings

log = logging.getLogger(__name__)

ALERT_HISTORY_LIMIT = 100
# Hard cap for one refresh run: a wedged provider network call must never
# hold busy=True forever (the UI spinner would spin indefinitely).
REFRESH_TIMEOUT_SECONDS = 120.0


class RefreshBusy(RuntimeError):
    """A refresh is already running (concurrent POST /api/refresh)."""


class NoProviders(RuntimeError):
    """No provider is enabled in config/settings."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def discover_config(path: str | None) -> str | None:
    """Explicit path wins; else $AUM_CONFIG (handled by load_config); else a
    ``config.json`` in the working directory (like the desktop app)."""
    if path:
        return path
    if os.environ.get("AUM_CONFIG"):
        return None
    candidate = os.path.join(os.getcwd(), "config.json")
    return candidate if os.path.isfile(candidate) else None


class AUMService:
    def __init__(self, config_path: str | None = None,
                 settings_file: str | None = None,
                 auto_refresh: bool = True):
        self._config_path = discover_config(config_path)
        self.settings = AppSettings(path=settings_file).load()
        self._config: dict[str, Any] | None = None
        self._config_error: str | None = None
        self._monitor: Monitor | None = None
        self._provider_meta: list[dict] = []
        self._snapshot: dict = empty_snapshot()
        self._lock = threading.RLock()
        self._busy = False
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._alerts = AlertEngine()
        self._alert_history: deque = deque(maxlen=ALERT_HISTORY_LIMIT)
        self._started_at = _utcnow()
        self._last_refresh_at: datetime | None = None
        self._refresh_count = 0

        self._config, self._config_error = self._load_config_quiet()
        if self._config is not None:
            self._provider_meta = provider_meta_from_config(
                self._config, self.settings.accounts(),
                self.settings.removed_providers())

        if auto_refresh:
            self.start()

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Start the background auto-refresh loop (daemon thread)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._loop,
                                        name="aum-api-refresh",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the background loop.  Safe to call more than once."""
        self._stop.set()
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.refresh()
            except RefreshBusy:
                # A manual refresh (POST /api/refresh) or an earlier wake
                # is already running — skip this cycle silently instead of
                # spamming ERROR traces for an expected overlap.
                log.debug("refresh already running — skipping cycle")
            except Exception:  # noqa: BLE001 - loop must never die
                log.exception("background refresh failed")
            try:
                interval = max(15.0, float(self.settings.refresh_interval))
            except (TypeError, ValueError):
                interval = 300.0
            self._wake.wait(timeout=interval)
            self._wake.clear()

    @property
    def uptime_seconds(self) -> float:
        return max(0.0, (_utcnow() - self._started_at).total_seconds())

    # ------------------------------------------------------------------
    # configuration / settings
    # ------------------------------------------------------------------
    def _load_config_quiet(self) -> tuple[dict | None, str | None]:
        try:
            return load_config(self._config_path), None
        except FileNotFoundError:
            return None, f"config file not found: {self._config_path}"
        except Exception as e:  # noqa: BLE001 - surfaced on refresh
            return None, f"{type(e).__name__}: {e}"

    def registered_providers(self) -> dict[str, dict]:
        """Registry metadata (display names, resources, credential hints —
        key NAMES only, never values) for a future settings UI."""
        return provider_info()

    def rebuild(self) -> None:
        """Recreate providers/meta from current config + settings.  Called
        after any settings change; takes effect on the next refresh."""
        with self._lock:
            config, error = self._load_config_quiet()
            self._config_error = error
            self._config = config
            if error or config is None:
                self._monitor = None
                self._provider_meta = []
                return
            self._provider_meta = provider_meta_from_config(
                self._config, self.settings.accounts(),
                self.settings.removed_providers())
            providers = build_providers(self._config,
                                        self.settings.accounts())
            self._monitor = Monitor(providers) if providers else None

    def _ensure_backend(self) -> None:
        with self._lock:
            if self._monitor is not None:
                return
            if self._config_error:
                raise RuntimeError(self._config_error)
            config = load_config(self._config_path)
            self._config = config
            self._provider_meta = provider_meta_from_config(
                self._config, self.settings.accounts(),
                self.settings.removed_providers())
            providers = build_providers(self._config,
                                        self.settings.accounts())
            self._monitor = Monitor(providers) if providers else None
            if not providers:
                raise NoProviders(
                    "no providers enabled (check settings / config)")

    # ------------------------------------------------------------------
    # refresh + snapshot
    # ------------------------------------------------------------------
    def refresh(self) -> dict:
        """Run one synchronous refresh (all providers, isolated).  Returns
        the fresh snapshot.  Raises RefreshBusy if one is already running.

        A hard watchdog bounds the whole run: even if a provider's network
        call wedges past every timeout/retry, ``busy`` is always reset so
        the UI spinner can never spin forever.
        """
        with self._lock:
            if self._busy:
                raise RefreshBusy("a refresh is already running")
            self._busy = True
        started = _utcnow()
        t0 = time.monotonic()
        error: str | None = None
        records: list[UsageRecord] = []
        failures: list[ProviderFailure] = []
        try:
            self._ensure_backend()
        except Exception as e:  # noqa: BLE001 - failure contract
            log.exception("refresh failed")
            error = f"{type(e).__name__}: {e}"
        if error is None and self._monitor is not None:
            result: dict = {}

            def _run() -> None:
                try:
                    result["records"], result["failures"] = \
                        self._monitor.run()
                except Exception as e:  # noqa: BLE001 - failure contract
                    result["error"] = f"{type(e).__name__}: {e}"

            worker = threading.Thread(target=_run,
                                      name="aum-refresh-watchdog",
                                      daemon=True)
            worker.start()
            worker.join(timeout=REFRESH_TIMEOUT_SECONDS)
            if worker.is_alive():
                # Watchdog: give up the result, reset busy, keep the last
                # snapshot.  The next interval/refresh starts a new run.
                error = (f"refresh exceeded {REFRESH_TIMEOUT_SECONDS:.0f}s "
                         "watchdog timeout and was abandoned")
                log.error(error)
            else:
                records = result.get("records") or []
                failures = result.get("failures") or []
                error = result.get("error") or error
        finished = _utcnow()
        snap = make_snapshot(
            records, failures, self._provider_meta,
            started_at=started, finished_at=finished, refresh_error=error,
        )
        with self._lock:
            self._snapshot = snap
            self._last_refresh_at = finished
            self._refresh_count += 1
            self._busy = False
        # Alerts run outside the busy lock; a broken notifier must never
        # affect the refresh result.
        try:
            emitted = self._alerts.check(snap, self.settings)
            if emitted:
                self._alert_history.extend(emitted)
        except Exception:  # noqa: BLE001 - alerts are best-effort
            log.exception("alert engine failed")
        return snap

    def request_refresh(self) -> None:
        """Wake the background loop so it refreshes as soon as possible."""
        self._wake.set()

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._snapshot)

    def refresh_info(self) -> dict:
        with self._lock:
            return {
                "started_at": self._started_at.isoformat(),
                "last_refresh_at": self._last_refresh_at.isoformat()
                if self._last_refresh_at else None,
                "refresh_count": self._refresh_count,
                "busy": self._busy,
            }

    # ------------------------------------------------------------------
    # alerts + statistics
    # ------------------------------------------------------------------
    def alerts_state(self) -> dict:
        """Current alert configuration, active items and recent history."""
        return {
            "enabled": bool(self.settings.alerts_enabled),
            "cooldown_minutes": float(self.settings.alert_cooldown_minutes),
            "active": self._alerts.active_alerts(),
            "history": list(self._alert_history),
        }

    def reset_alerts(self) -> None:
        self._alerts.reset()

    def statistics(self) -> dict:
        snap = self.snapshot()
        records = snap["records"]
        providers = snap["providers"]
        failures = snap["failures"]

        status_counts: dict[str, int] = {}
        enabled = 0
        for p in providers:
            status_counts[p["status"]] = status_counts.get(p["status"], 0) + 1
            if p.get("enabled"):
                enabled += 1

        records_by_status: dict[str, int] = {}
        for r in records:
            records_by_status[r["status"]] = \
                records_by_status.get(r["status"], 0) + 1

        return {
            "updated_at": snap["updated_at"],
            "refresh": snap["refresh"],
            "summary": {
                "services_registered": len(providers),
                "services_enabled": enabled,
                "service_status": status_counts,
                "records_total": len(records),
                "records_by_status": records_by_status,
                "provider_failures": len(failures),
                "active_alerts": len(self._alerts.active_alerts()),
                "alert_history_size": len(self._alert_history),
            },
            "usage": {
                "worst_remaining_percent": self._worst_remaining(records),
                "lowest_balance": self._lowest_balance(records),
            },
            "by_provider": self._by_provider(providers, records),
        }

    @staticmethod
    def _worst_remaining(records: list[dict]) -> dict | None:
        best: dict | None = None
        for r in records:
            pct = r.get("percentage")
            if pct is None or r.get("status") in ("error", "unavailable"):
                continue
            try:
                remaining = 100.0 - float(pct)
            except (TypeError, ValueError):
                continue
            if best is None or remaining < best["remaining_percent"]:
                best = {
                    "provider": r["provider"],
                    "account_id": r.get("account_id", "main"),
                    "resource": r["resource"],
                    "remaining_percent": remaining,
                }
        return best

    @staticmethod
    def _lowest_balance(records: list[dict]) -> dict | None:
        best: dict | None = None
        for r in records:
            remaining = r.get("remaining")
            if remaining is None or r.get("status") in ("error", "unavailable"):
                continue
            meta = r.get("meta") or {}
            if not meta.get("currency"):
                continue
            try:
                remaining = float(remaining)
            except (TypeError, ValueError):
                continue
            if best is None or remaining < best["remaining"]:
                best = {
                    "provider": r["provider"],
                    "account_id": r.get("account_id", "main"),
                    "resource": r["resource"],
                    "remaining": remaining,
                    "currency": meta["currency"],
                }
        return best

    @staticmethod
    def _by_provider(providers: list[dict], records: list[dict]) -> list[dict]:
        grouped: dict[tuple[str, str], int] = {}
        for r in records:
            key = (r["provider"], r.get("account_id", "main"))
            grouped[key] = grouped.get(key, 0) + 1
        out = []
        for p in providers:
            key = (p["id"], p.get("account_id", "main"))
            out.append({
                "provider": p["id"],
                "account_id": p.get("account_id", "main"),
                "account": p["account"],
                "enabled": bool(p.get("enabled")),
                "status": p["status"],
                "records": grouped.get(key, 0),
            })
        return out
