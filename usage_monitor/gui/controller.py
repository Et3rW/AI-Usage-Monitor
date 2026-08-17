"""GUI controller: the only bridge between the Tk view and the monitor backend.

Decoupling contract (enforced by tests/test_gui_controller.py):

- The Tk view (``app.py``) never imports providers, the HTTP layer,
  credentials or the Monitor; it only talks to this controller and renders
  plain JSON-safe snapshots.
- Credentials are resolved inside the provider layer (env var → app
  credential store → local env file) and never appear in snapshots, UI
  strings or logs.  The settings window writes credentials ONLY through
  controller methods (``set_account_credential`` etc.).
- Refresh runs on a background thread so the UI never blocks on network I/O;
  finished snapshots are delivered through a thread-safe queue.
- Settings changes take effect immediately: ``rebuild()`` recreates the
  provider set from the current settings.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

from ..config import load_config
from ..models import ProviderFailure, UsageRecord
from ..monitor import Monitor
from ..providers import PROVIDER_CLASSES, build_providers, provider_info
from ..settings import AppSettings

log = logging.getLogger(__name__)

# The exact set of fields a snapshot record may carry.  Anything else would
# be a credential-leak risk; tests assert this stays closed.
ALLOWED_RECORD_KEYS = frozenset({
    "provider", "account", "account_id", "resource", "used", "limit",
    "remaining", "percentage", "reset_at", "updated_at", "status", "error",
    "meta",
})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _load_config_quiet(path: str | None) -> tuple[dict | None, str | None]:
    """Load config without raising; returns (config, error_message)."""
    try:
        return load_config(path), None
    except FileNotFoundError:
        return None, f"config file not found: {path}"
    except json.JSONDecodeError as e:  # pragma: no cover - defensive
        return None, f"invalid config JSON: {e}"


def _discover_config(path: str | None) -> str | None:
    """Explicit path wins; else AUM_CONFIG (handled by load_config); else a
    ``config.json`` next to the frozen EXE (or in the working directory),
    so users can drop a config file beside the executable."""
    if path:
        return path
    if os.environ.get("AUM_CONFIG"):
        return None
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.getcwd()
    candidate = os.path.join(base, "config.json")
    return candidate if os.path.isfile(candidate) else None


def provider_meta_from_config(config: dict | None,
                              accounts: list[dict] | None = None,
                              removed_providers: list[str] | None = None
                              ) -> list[dict]:
    """[{id, account, account_id, enabled}] for every registered provider and
    its accounts.  Providers disabled in config are still listed with
    enabled=False (so the UI can show "disconnected").  ``accounts=None``
    uses each provider's built-in defaults.  Providers whose accounts were
    deleted down to zero (``removed_providers``) are omitted entirely —
    their default account must not resurrect."""
    meta: list[dict] = []
    config = config or {}
    removed = set(removed_providers or [])
    if accounts is None:
        accounts = _default_account_list(config)
    for cls in PROVIDER_CLASSES:
        cfg = (config.get("providers") or {}).get(cls.name, {})
        if not isinstance(cfg, dict):
            cfg = {}
        if "enabled" in cfg:
            enabled = cfg["enabled"]  # explicit config wins
        elif any(a.get("provider") == cls.name for a in accounts):
            # The user added account(s) in the GUI settings: that is an
            # explicit opt-in, even for providers that default to disabled
            # (e.g. DeepSeek).  Without this a freshly added account would
            # stay "disconnected" forever.
            enabled = True
        else:
            enabled = cls.default_enabled
        if isinstance(enabled, str):
            enabled = enabled.lower() not in ("false", "0", "no")
        acc_list = [a for a in accounts if a.get("provider") == cls.name]
        if not acc_list:
            if cls.name in removed:
                continue  # user deleted every account of this provider
            acc_list = [{"id": "main", "name": cls.display_name,
                         "enabled": True}]
        for acc in acc_list:
            acc_enabled = acc.get("enabled", True)
            if isinstance(acc_enabled, str):
                acc_enabled = acc_enabled.lower() not in ("false", "0", "no")
            meta.append({
                "id": cls.name,
                "account_id": str(acc.get("id") or "main"),
                "account": str(acc.get("name") or cls.display_name),
                "enabled": bool(enabled and acc_enabled),
            })
    return meta


def _default_account_list(config: dict | None) -> list[dict]:
    """Built-in default accounts for every config-enabled provider."""
    out: list[dict] = []
    config = config or {}
    for cls in PROVIDER_CLASSES:
        cfg = (config.get("providers") or {}).get(cls.name, {})
        if not isinstance(cfg, dict):
            cfg = {}
        value = cfg.get("enabled", cls.default_enabled)
        if isinstance(value, str):
            value = value.lower() not in ("false", "0", "no")
        if not value:
            continue
        accs = list(cls.default_accounts) or [
            {"id": "main", "name": cls.display_name, "enabled": True}]
        for acc in accs:
            out.append({
                "provider": cls.name,
                "id": str(acc.get("id") or "main"),
                "name": str(acc.get("name") or cls.display_name),
                "enabled": bool(acc.get("enabled", True)),
            })
    return out


def _provider_status(
    pid: str,
    account_id: str,
    records: list[UsageRecord],
    failures: list[ProviderFailure],
) -> tuple[str, str | None]:
    for f in failures:
        if f.provider == pid and f.account_id == account_id:
            return "error", f.error
    recs = [r for r in records
            if r.provider == pid and r.account_id == account_id]
    if not recs:
        return "unavailable", "no data"
    order = {"error": 0, "unavailable": 1, "warning": 2, "ok": 3}
    worst = min(recs, key=lambda r: order.get(r.status, 4))
    if worst.status == "ok":
        return "ok", None
    return worst.status, worst.error


def make_snapshot(
    records: list[UsageRecord],
    failures: list[ProviderFailure],
    provider_meta: list[dict],
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    refresh_error: str | None = None,
) -> dict:
    """Assemble the credential-free JSON-safe snapshot the view renders.

    Every value here is either a primitive, an ISO timestamp or a record
    from models.UsageRecord.to_dict() — never a credential.
    """
    started_at = started_at or _utcnow()
    finished_at = finished_at or _utcnow()
    updated_at = max((r.updated_at for r in records), default=None)
    providers = []
    for meta in provider_meta:
        if not meta.get("enabled"):
            status, error = "disabled", None
        else:
            status, error = _provider_status(
                meta["id"], meta.get("account_id", "main"), records, failures)
        providers.append({
            **meta,
            "account_id": meta.get("account_id", "main"),
            "status": status,
            "error": error,
        })
    return {
        "updated_at": updated_at.isoformat() if updated_at else None,
        "records": [r.to_dict() for r in records],
        "failures": [f.to_dict() for f in failures],
        "providers": providers,
        "refresh": {
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "elapsed_ms": int((finished_at - started_at).total_seconds() * 1000),
            "error": refresh_error,
        },
    }


def empty_snapshot(error: str | None = None) -> dict:
    now = _utcnow()
    return make_snapshot([], [], [], now, now, error)


class UsageController:
    """Thread-safe facade over the Monitor backend for the GUI view."""

    def __init__(self, config_path: str | None = None,
                 refresh_interval: float | None = None,
                 settings: AppSettings | None = None):
        self._config_path = _discover_config(config_path)
        self._interval_override = refresh_interval
        self.settings = settings or AppSettings().load()
        self._config: dict[str, Any] | None = None
        self._config_error: str | None = None
        self._monitor: Monitor | None = None
        self._provider_meta: list[dict] = []
        self._snapshot: dict = empty_snapshot()
        self._lock = threading.Lock()
        self._busy = False
        self._queue: "queue.Queue[dict]" = queue.Queue()

        self._config, self._config_error = _load_config_quiet(self._config_path)
        if self._config is not None:
            self._provider_meta = provider_meta_from_config(
                self._config, self.settings.accounts(),
                self.settings.removed_providers())

    # -- configuration accessors -----------------------------------------
    @property
    def refresh_interval(self) -> float:
        if self._interval_override:
            try:
                return max(15.0, float(self._interval_override))
            except (TypeError, ValueError):  # pragma: no cover - defensive
                pass
        # GUI settings win once the user has a settings file; otherwise
        # honour the legacy config.json value.
        if self.settings.is_configured:
            return max(15.0, float(self.settings.refresh_interval))
        cfg = self._config or {}
        try:
            return max(15.0, float(cfg.get("gui", {}).get("refresh_interval", 300)))
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return 300.0

    @property
    def auto_refresh(self) -> bool:
        cfg = self._config or {}
        v = cfg.get("gui", {}).get("auto_refresh", True)
        return not (isinstance(v, str) and v.lower() in ("false", "0", "no")) \
            and bool(v)

    @property
    def provider_meta(self) -> list[dict]:
        return list(self._provider_meta)

    @property
    def registered_providers(self) -> dict[str, dict]:
        """Metadata for every registered provider (for the settings UI)."""
        return provider_info()

    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def last_snapshot(self) -> dict:
        with self._lock:
            return self._snapshot

    # -- settings-driven lifecycle ---------------------------------------
    def rebuild(self) -> None:
        """Recreate providers/meta from current config + settings.  Called
        after any settings change; takes effect on the next refresh."""
        with self._lock:
            if self._config_error:
                self._monitor = None
                self._provider_meta = []
                return
            try:
                config = load_config(self._config_path)
            except Exception as e:  # noqa: BLE001 - surfaced next refresh
                self._monitor = None
                self._provider_meta = []
                self._config_error = f"{type(e).__name__}: {e}"
                return
            self._config = config
            self._provider_meta = provider_meta_from_config(
                self._config, self.settings.accounts(),
                self.settings.removed_providers())
            providers = build_providers(self._config, self.settings.accounts())
            self._monitor = Monitor(providers) if providers else None

    # -- account / credential management (settings window only) ----------
    def accounts(self) -> list[dict]:
        return self.settings.accounts()

    def account_names(self, provider: str) -> list[dict]:
        return self.settings.account_names(provider)

    def add_account(self, provider: str, account_id: str, name: str,
                    enabled: bool = True) -> bool:
        return self.settings.add_account(provider, account_id, name, enabled)

    def remove_account(self, provider: str, account_id: str) -> bool:
        return self.settings.remove_account(provider, account_id)

    def set_account_enabled(self, provider: str, account_id: str,
                            enabled: bool) -> None:
        self.settings.set_account_enabled(provider, account_id, enabled)

    def set_active_account(self, provider: str, account_id: str) -> None:
        self.settings.set_active_account(provider, account_id)

    def set_account_credential(self, provider: str, account_id: str,
                               key: str) -> None:
        """Store an API key in the local credential store.  The key is never
        logged, shown, or put into snapshots."""
        from ..credentials import set_credential

        # canonical key name without instantiating the provider class
        pid = provider.upper().replace("-", "_")
        aid = str(account_id).upper().replace("-", "_")
        set_credential(f"AUM_{pid}_{aid}_KEY", key)

    def has_account_credential(self, provider: str, account_id: str) -> bool:
        from ..credentials import has_credential

        pid = provider.upper().replace("-", "_")
        aid = str(account_id).upper().replace("-", "_")
        return has_credential(f"AUM_{pid}_{aid}_KEY")

    def clear_account_credential(self, provider: str, account_id: str) -> None:
        from ..credentials import delete_credential

        pid = provider.upper().replace("-", "_")
        aid = str(account_id).upper().replace("-", "_")
        delete_credential(f"AUM_{pid}_{aid}_KEY")

    # -- refresh lifecycle ------------------------------------------------
    def start_refresh(self) -> bool:
        """Kick off a background refresh. Returns False if one is running."""
        with self._lock:
            if self._busy:
                return False
            self._busy = True
        threading.Thread(target=self._worker, name="aum-refresh",
                         daemon=True).start()
        return True

    def poll(self) -> list[dict]:
        """Drain finished snapshots (call from the UI thread)."""
        out: list[dict] = []
        while True:
            try:
                out.append(self._queue.get_nowait())
            except queue.Empty:
                return out

    # -- internals ---------------------------------------------------------
    def _ensure_backend(self) -> None:
        if self._monitor is not None:
            return
        if self._config_error:
            raise RuntimeError(self._config_error)
        self._config = load_config(self._config_path)
        self._provider_meta = provider_meta_from_config(
            self._config, self.settings.accounts(),
            self.settings.removed_providers())
        self._monitor = Monitor(build_providers(self._config,
                                                self.settings.accounts()))
        if not self._monitor.providers:
            raise RuntimeError("no providers enabled (check settings)")

    def _worker(self) -> None:
        started = _utcnow()
        t0 = time.monotonic()
        error: str | None = None
        records: list[UsageRecord] = []
        failures: list[ProviderFailure] = []
        try:
            self._ensure_backend()
            records, failures = self._monitor.run()
        except Exception as e:  # noqa: BLE001 - backend failure contract
            log.exception("GUI refresh failed")
            error = f"{type(e).__name__}: {e}"
        finished = _utcnow()
        snap = make_snapshot(
            records, failures, self._provider_meta,
            started_at=started, finished_at=finished, refresh_error=error,
        )
        with self._lock:
            self._snapshot = snap
            self._busy = False
        self._queue.put(snap)
        log.info("GUI refresh finished in %.0f ms (records=%d, failures=%d)",
                 (time.monotonic() - t0) * 1000, len(records), len(failures))
