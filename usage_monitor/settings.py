"""User-facing application settings (GUI-managed).

Everything the user can change in the settings window lives here and is
persisted as JSON in ``%LOCALAPPDATA%\\AIUsageMonitor\\settings.json``
(overridable with ``AUM_SETTINGS_FILE`` for tests / portable installs).

Security rule: credentials are NEVER stored in this file.  API keys live in
the separate credential store (usage_monitor.credentials), which is
permission-restricted and kept out of snapshots, logs and the GUI.

Settings apply immediately: the GUI rebuilds labels / widgets / providers
after every change, so there is no "restart required" UX.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from copy import deepcopy
from typing import Any

log = logging.getLogger(__name__)

APP_DIR_NAME = "AIUsageMonitor"

# --------------------------------------------------------------------------
# Effective-account resolution needs provider metadata (display names,
# default accounts, resources, threshold defaults).  Imported lazily to keep
# this module import-light and cycle-free.
# --------------------------------------------------------------------------


def _provider_info() -> dict[str, dict]:
    from .providers import provider_info

    return provider_info()


def _default_thresholds() -> dict[str, float]:
    out: dict[str, float] = {}
    for pid, info in _provider_info().items():
        for resource, threshold in info.get("threshold_defaults", {}).items():
            out[f"{pid}.{resource}"] = float(threshold)
    return out


def _default_active_accounts() -> dict[str, str]:
    out: dict[str, str] = {}
    for pid, info in _provider_info().items():
        for acc in info.get("default_accounts", []):
            if acc.get("enabled", True):
                out[pid] = str(acc["id"])
                break
    return out


def default_settings() -> dict[str, Any]:
    return {
        "language": "zh",              # "zh" | "en"
        "display_mode": "bar",         # "bar" (progress bars) | "percent"
        # UI theme: "dark" (Aurora Night) | "light" (Aurora Day) | "system"
        # ("system" follows the Windows light/dark preference live).
        "theme": "dark",
        "start_on_boot": False,        # autostart with Windows
        "minimize_to_tray": True,      # close main window -> tray, not exit
        "refresh_interval": 300.0,     # seconds between auto refreshes
        "alerts_enabled": True,        # master switch for quota alerts
        "alert_cooldown_minutes": 30,  # min minutes between alerts per item
        "thresholds": _default_thresholds(),   # "provider.resource" -> value
        # Per-item alert switches: "provider.resource" -> bool.  Missing
        # entries default to enabled, so existing settings files keep
        # working without this key.
        "alert_items_enabled": {},
        "accounts": [],                # [{provider, id, name, enabled}]
        "active_accounts": _default_active_accounts(),  # provider -> account id
        # Providers whose accounts the user deleted down to zero.  Without
        # this marker the built-in default account (e.g. Zen "main") would
        # silently reappear after the last account is removed, so the account
        # could never actually be deleted.
        "removed_providers": [],       # [provider id, ...]
        # Cards the user manually hid from the main dashboard:
        # ["<provider>|<account_id>", ...].  Hidden cards are still
        # monitored and alerted — only the main-window card is not shown.
        "hidden_cards": [],
    }


def settings_path() -> str | None:
    """Resolve the settings file path (env override wins, then LOCALAPPDATA)."""
    override = os.environ.get("AUM_SETTINGS_FILE")
    if override:
        return override
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = os.environ.get("TEMP")
    if not base:
        return None
    return os.path.join(base, APP_DIR_NAME, "settings.json")


def _coerce(raw: dict) -> dict:
    """Merge a loaded file onto defaults, keeping the schema stable."""
    merged = default_settings()
    if not isinstance(raw, dict):
        return merged
    merged = _deep_merge(merged, raw)
    # defensive type fixes
    if merged["language"] not in ("zh", "en"):
        merged["language"] = "zh"
    if merged["display_mode"] not in ("bar", "percent"):
        merged["display_mode"] = "bar"
    if merged["theme"] not in ("dark", "light", "system"):
        merged["theme"] = "dark"
    try:
        merged["refresh_interval"] = max(15.0, float(merged["refresh_interval"]))
    except (TypeError, ValueError):
        merged["refresh_interval"] = 300.0
    for key, value in list(merged["thresholds"].items()):
        try:
            merged["thresholds"][key] = float(value)
        except (TypeError, ValueError):
            merged["thresholds"].pop(key, None)
    switches = merged.get("alert_items_enabled")
    if not isinstance(switches, dict):
        merged["alert_items_enabled"] = {}
    else:
        merged["alert_items_enabled"] = {
            str(k): _as_bool(v) for k, v in switches.items()}
    accounts = merged.get("accounts")
    if not isinstance(accounts, list):
        merged["accounts"] = []
    else:
        cleaned = []
        for acc in accounts:
            if not isinstance(acc, dict) or not acc.get("provider") or not acc.get("id"):
                continue
            cleaned.append({
                "provider": str(acc["provider"]),
                "id": str(acc["id"]),
                "name": str(acc.get("name") or acc["provider"]),
                "enabled": _as_bool(acc.get("enabled", True)),
            })
        merged["accounts"] = cleaned
    active = merged.get("active_accounts")
    if not isinstance(active, dict):
        merged["active_accounts"] = _default_active_accounts()
    removed = merged.get("removed_providers")
    if not isinstance(removed, list):
        merged["removed_providers"] = []
    else:
        merged["removed_providers"] = [str(p) for p in removed if p]
    hidden = merged.get("hidden_cards")
    if not isinstance(hidden, list):
        merged["hidden_cards"] = []
    else:
        merged["hidden_cards"] = [str(k) for k in hidden if k]
    return merged


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() not in ("false", "0", "no", "")
    return bool(value)


class AppSettings:
    """Thread-safe, auto-saving settings store.

    Load-on-first-access (lazy) so tests / CLI can run without a settings
    file; ``load()`` is called explicitly by the GUI.
    """

    def __init__(self, path: str | None = None):
        self._path = path or settings_path()
        self._lock = threading.RLock()
        self._data: dict[str, Any] | None = None
        self._loaded_from_disk = False

    # -- persistence ------------------------------------------------------
    def load(self) -> "AppSettings":
        raw: dict = {}
        if self._path:
            try:
                with open(self._path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                self._loaded_from_disk = True
            except FileNotFoundError:
                pass
            except (OSError, json.JSONDecodeError) as e:
                log.warning("settings load failed (%s); using defaults", e)
        with self._lock:
            self._data = _coerce(raw)
        return self

    @property
    def is_configured(self) -> bool:
        """True when a settings file existed on disk (user has customized
        settings at least once)."""
        return self._loaded_from_disk

    def save(self) -> None:
        with self._lock:
            data = deepcopy(self._data or default_settings())
        if not self._path:
            return
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self._path)
        except OSError as e:  # pragma: no cover - best effort
            log.warning("settings save failed: %s", e)

    def _d(self) -> dict:
        with self._lock:
            if self._data is None:
                self._data = _coerce({})
            return self._data

    # -- accessors --------------------------------------------------------
    @property
    def language(self) -> str:
        return str(self._d().get("language", "zh"))

    @language.setter
    def language(self, value: str) -> None:
        value = value if value in ("zh", "en") else "zh"
        with self._lock:
            self._d()["language"] = value
        self.save()

    @property
    def display_mode(self) -> str:
        return str(self._d().get("display_mode", "bar"))

    @display_mode.setter
    def display_mode(self, value: str) -> None:
        value = value if value in ("bar", "percent") else "bar"
        with self._lock:
            self._d()["display_mode"] = value
        self.save()

    @property
    def theme(self) -> str:
        """UI theme: "dark" | "light" | "system" (follow Windows)."""
        return str(self._d().get("theme", "dark"))

    @theme.setter
    def theme(self, value: str) -> None:
        value = value if value in ("dark", "light", "system") else "dark"
        with self._lock:
            self._d()["theme"] = value
        self.save()

    @property
    def start_on_boot(self) -> bool:
        return _as_bool(self._d().get("start_on_boot", False))

    @start_on_boot.setter
    def start_on_boot(self, value: bool) -> None:
        with self._lock:
            self._d()["start_on_boot"] = bool(value)
        self.save()

    @property
    def minimize_to_tray(self) -> bool:
        return _as_bool(self._d().get("minimize_to_tray", True))

    @minimize_to_tray.setter
    def minimize_to_tray(self, value: bool) -> None:
        with self._lock:
            self._d()["minimize_to_tray"] = bool(value)
        self.save()

    @property
    def refresh_interval(self) -> float:
        try:
            return max(15.0, float(self._d().get("refresh_interval", 300.0)))
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return 300.0

    @refresh_interval.setter
    def refresh_interval(self, value: float) -> None:
        with self._lock:
            self._d()["refresh_interval"] = max(15.0, float(value))
        self.save()

    @property
    def alerts_enabled(self) -> bool:
        return _as_bool(self._d().get("alerts_enabled", True))

    @alerts_enabled.setter
    def alerts_enabled(self, value: bool) -> None:
        with self._lock:
            self._d()["alerts_enabled"] = bool(value)
        self.save()

    @property
    def alert_cooldown_minutes(self) -> float:
        try:
            return max(0.0, float(self._d().get("alert_cooldown_minutes", 30)))
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return 30.0

    @alert_cooldown_minutes.setter
    def alert_cooldown_minutes(self, value: float) -> None:
        with self._lock:
            self._d()["alert_cooldown_minutes"] = max(0.0, float(value))
        self.save()

    # -- thresholds -------------------------------------------------------
    def thresholds(self) -> dict[str, float]:
        return dict(self._d().get("thresholds", {}))

    def threshold(self, provider: str, resource: str) -> float | None:
        value = self._d().get("thresholds", {}).get(f"{provider}.{resource}")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return None

    def set_threshold(self, provider: str, resource: str, value: float | None) -> None:
        with self._lock:
            thresholds = self._d().setdefault("thresholds", {})
            key = f"{provider}.{resource}"
            if value is None:
                thresholds.pop(key, None)
            else:
                thresholds[key] = float(value)
        self.save()

    # -- per-item alert switches -----------------------------------------
    def alert_item_enabled(self, provider: str, resource: str) -> bool:
        """Whether alerts for this item are enabled (default: True)."""
        switches = self._d().get("alert_items_enabled", {})
        if not isinstance(switches, dict):
            return True
        value = switches.get(f"{provider}.{resource}")
        return True if value is None else _as_bool(value)

    def set_alert_item_enabled(self, provider: str, resource: str,
                               enabled: bool) -> None:
        with self._lock:
            switches = self._d().setdefault("alert_items_enabled", {})
            switches[f"{provider}.{resource}"] = bool(enabled)
        self.save()

    # -- accounts ---------------------------------------------------------
    def _defaults_for(self, pid: str, info: dict) -> list[dict]:
        out: list[dict] = []
        for acc in info.get("default_accounts", []):
            out.append({
                "provider": pid,
                "id": str(acc.get("id") or "main"),
                "name": str(acc.get("name") or info["name"]),
                "enabled": _as_bool(acc.get("enabled", True)),
            })
        if not out and _provider_enabled_in_config(pid):
            out.append({"provider": pid, "id": "main",
                        "name": info["name"], "enabled": True})
        return out

    def _materialize_defaults(self, pid: str) -> None:
        """First explicit edit of a provider's accounts snapshots its built-in
        defaults into the stored list, so "main" is not silently dropped when
        a second account is added.  Providers the user emptied on purpose
        (removed_providers) are never re-materialized."""
        with self._lock:
            accounts = self._d().setdefault("accounts", [])
            if any(a.get("provider") == pid for a in accounts):
                return
            if pid in self._d().get("removed_providers", []):
                return
            info = _provider_info().get(pid, {})
            accounts.extend(self._defaults_for(pid, info))

    def removed_providers(self) -> list[str]:
        """Providers whose accounts the user deleted down to zero; their
        built-in default accounts must not reappear."""
        with self._lock:
            return list(self._d().get("removed_providers", []))

    # -- main-panel card visibility --------------------------------------
    def hidden_cards(self) -> set[str]:
        """Keys (``"<provider>|<account_id>"``) hidden from the main panel."""
        with self._lock:
            return set(self._d().get("hidden_cards", []))

    def is_card_visible(self, provider: str, account_id: str) -> bool:
        """Whether the (provider, account) card shows on the main panel.
        Hidden cards are still monitored and alerted."""
        return f"{provider}|{account_id}" not in self.hidden_cards()

    def set_card_visible(self, provider: str, account_id: str,
                         visible: bool) -> None:
        """Show/hide one card on the main panel (persisted)."""
        key = f"{provider}|{account_id}"
        with self._lock:
            hidden = self._d().setdefault("hidden_cards", [])
            if visible:
                if key in hidden:
                    hidden.remove(key)
            elif key not in hidden:
                hidden.append(key)
        self.save()

    def accounts(self) -> list[dict]:
        """Effective accounts per provider: explicit settings win, otherwise
        each provider's built-in default accounts — except for providers the
        user emptied on purpose (removed_providers), which stay empty."""
        out: list[dict] = []
        removed = set(self._d().get("removed_providers", []))
        for pid, info in _provider_info().items():
            explicit = [a for a in self._d().get("accounts", [])
                        if a.get("provider") == pid]
            if explicit:
                out.extend(deepcopy(explicit))
                continue
            if pid in removed:
                continue
            out.extend(self._defaults_for(pid, info))
        return out

    def account_names(self, provider: str) -> list[dict]:
        """All account ids+names for one provider (enabled or not)."""
        out: list[dict] = []
        for acc in self.accounts():
            if acc["provider"] == provider:
                out.append({"id": acc["id"], "name": acc["name"],
                            "enabled": bool(acc.get("enabled", True))})
        return out

    def add_account(self, provider: str, account_id: str, name: str,
                    enabled: bool = True) -> bool:
        account_id = _normalize_account_id(account_id)
        if not account_id:
            return False
        self._materialize_defaults(provider)
        with self._lock:
            accounts = self._d().setdefault("accounts", [])
            for acc in accounts:
                if acc.get("provider") == provider and acc.get("id") == account_id:
                    return False
            accounts.append({
                "provider": provider, "id": account_id,
                "name": name or provider, "enabled": enabled,
            })
            # A fresh account is an explicit re-opt-in: the provider may
            # fall back to its defaults again once this account is gone.
            removed = self._d().get("removed_providers", [])
            if provider in removed:
                removed.remove(provider)
        if enabled:
            self.set_active_account(provider, account_id)
        self.save()
        return True

    def remove_account(self, provider: str, account_id: str) -> bool:
        self._materialize_defaults(provider)
        with self._lock:
            accounts = self._d().get("accounts", [])
            before = len(accounts)
            self._d()["accounts"] = [a for a in accounts
                                     if not (a.get("provider") == provider
                                             and a.get("id") == account_id)]
            active = self._d().get("active_accounts", {})
            if active.get(provider) == account_id:
                active.pop(provider, None)
            if not any(a.get("provider") == provider
                       for a in self._d()["accounts"]):
                # Last account of this provider deleted: remember so the
                # built-in default account cannot silently come back.
                removed = self._d().setdefault("removed_providers", [])
                if provider not in removed:
                    removed.append(provider)
        changed = len(self._d()["accounts"]) != before
        if changed:
            self.save()
        return changed

    def set_account_enabled(self, provider: str, account_id: str,
                            enabled: bool) -> None:
        self._materialize_defaults(provider)
        with self._lock:
            for acc in self._d().get("accounts", []):
                if acc.get("provider") == provider and acc.get("id") == account_id:
                    acc["enabled"] = bool(enabled)
                    break
        if enabled:
            self.set_active_account(provider, account_id)
        self.save()

    def set_account_name(self, provider: str, account_id: str,
                         name: str) -> bool:
        """Rename one account (display label).  Returns False when the
        account does not exist."""
        self._materialize_defaults(provider)
        with self._lock:
            for acc in self._d().get("accounts", []):
                if acc.get("provider") == provider and acc.get("id") == account_id:
                    acc["name"] = str(name or provider)
                    self.save()
                    return True
        return False

    def set_active_account(self, provider: str, account_id: str) -> None:
        with self._lock:
            self._d().setdefault("active_accounts", {})[provider] = account_id
        self.save()

    def active_account(self, provider: str) -> str | None:
        active = self._d().get("active_accounts", {})
        wanted = active.get(provider)
        for acc in self.accounts():
            if (acc["provider"] == provider and acc["id"] == wanted
                    and acc.get("enabled", True)):
                return acc["id"]
        for acc in self.accounts():  # fall back to first enabled
            if acc["provider"] == provider and acc.get("enabled", True):
                return acc["id"]
        return None

    def as_dict(self) -> dict:
        return deepcopy(self._d())

    def set_many(self, updates: dict) -> None:
        """Apply several validated fields at once (used by the settings UI)."""
        with self._lock:
            data = self._d()
            if "language" in updates:
                data["language"] = updates["language"] \
                    if updates["language"] in ("zh", "en") else "zh"
            if "display_mode" in updates:
                data["display_mode"] = updates["display_mode"] \
                    if updates["display_mode"] in ("bar", "percent") else "bar"
            if "theme" in updates:
                data["theme"] = updates["theme"] \
                    if updates["theme"] in ("dark", "light", "system") \
                    else "dark"
            if "start_on_boot" in updates:
                data["start_on_boot"] = bool(updates["start_on_boot"])
            if "minimize_to_tray" in updates:
                data["minimize_to_tray"] = bool(updates["minimize_to_tray"])
            if "alerts_enabled" in updates:
                data["alerts_enabled"] = bool(updates["alerts_enabled"])
            if "refresh_interval" in updates:
                try:
                    data["refresh_interval"] = max(
                        15.0, float(updates["refresh_interval"]))
                except (TypeError, ValueError):
                    pass
            if "alert_cooldown_minutes" in updates:
                try:
                    data["alert_cooldown_minutes"] = max(
                        0.0, float(updates["alert_cooldown_minutes"]))
                except (TypeError, ValueError):
                    pass
            if "thresholds" in updates and isinstance(updates["thresholds"], dict):
                thresholds = data.setdefault("thresholds", {})
                for key, value in updates["thresholds"].items():
                    if value is None:
                        thresholds.pop(key, None)
                    else:
                        try:
                            thresholds[key] = float(value)
                        except (TypeError, ValueError):
                            continue
            if "alert_items_enabled" in updates \
                    and isinstance(updates["alert_items_enabled"], dict):
                switches = data.setdefault("alert_items_enabled", {})
                for key, value in updates["alert_items_enabled"].items():
                    switches[str(key)] = _as_bool(value)
            if "hidden_cards" in updates and isinstance(
                    updates["hidden_cards"], (list, set)):
                data["hidden_cards"] = [
                    str(k) for k in updates["hidden_cards"] if k]
        self.save()


def _provider_enabled_in_config(pid: str) -> bool:
    try:
        from .config import load_config

        cfg = load_config(None)
        value = (cfg.get("providers") or {}).get(pid, {}).get("enabled", False)
        if isinstance(value, str):
            return value.lower() not in ("false", "0", "no")
        return bool(value)
    except Exception:  # noqa: BLE001 - best effort
        return False


def _normalize_account_id(account_id: str) -> str:
    out = []
    for ch in str(account_id).strip().lower():
        if ch.isalnum() or ch in ("-", "_"):
            out.append(ch)
        else:
            out.append("-")
    text = "".join(out).strip("-")
    return text[:32]
