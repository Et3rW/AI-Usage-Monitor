"""GET / PUT /api/settings — read and update application settings.

The payload is the same JSON the desktop app persists in settings.json
(language, display mode, theme, thresholds, per-item alert switches,
accounts, ...).  Credentials are NEVER part of this resource: API keys live
in the local credential store / environment, as in the desktop app.

PUT semantics: partial update — only the fields present in the body are
changed.  Unknown fields are rejected (422) so typos cannot silently create
settings.  After a successful update the provider set is rebuilt and a
background refresh is triggered.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ..deps import get_service
from ..envelope import ApiError, ok
from ..service import AUMService

router = APIRouter(prefix="/api/settings", tags=["settings"])


class AccountUpdate(BaseModel):
    provider: str
    id: str = Field(min_length=1, max_length=64)
    name: str | None = None
    enabled: bool = True


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["zh", "en"] | None = None
    display_mode: Literal["bar", "percent"] | None = None
    theme: Literal["dark", "light", "system"] | None = None
    start_on_boot: bool | None = None
    minimize_to_tray: bool | None = None
    alerts_enabled: bool | None = None
    refresh_interval: float | None = Field(default=None, ge=15.0)
    alert_cooldown_minutes: float | None = Field(default=None, ge=0.0)
    thresholds: dict[str, float] | None = None
    alert_items_enabled: dict[str, bool] | None = None
    hidden_cards: list[str] | None = None
    accounts: list[AccountUpdate] | None = None


@router.get("")
def get_settings(service: AUMService = Depends(get_service)):
    return ok(service.settings.as_dict())


@router.put("")
def update_settings(update: SettingsUpdate,
                    service: AUMService = Depends(get_service)):
    payload = update.model_dump(exclude_unset=True)

    if "accounts" in payload:
        _reconcile_accounts(service.settings, payload["accounts"])
        payload.pop("accounts")

    if payload:
        service.settings.set_many(payload)

    if "start_on_boot" in payload:
        # Restored: the desktop app writes the HKCU Run key here.  The web
        # settings page only stores the flag, so the registry sync lives on
        # the backend (a failure surface here, not silently drop it).
        from usage_monitor import autostart

        if not autostart.sync(bool(payload["start_on_boot"])):
            raise ApiError(500, "AUTOSTART_FAILED",
                           "could not update the autostart registry entry",
                           {"start_on_boot": payload["start_on_boot"]})

    if any(k in payload for k in ("thresholds", "alert_items_enabled",
                                  "alerts_enabled")):
        # Threshold semantics changed: forget cooldown/dedup state so the
        # next refresh can alert immediately under the new rules.
        service.reset_alerts()

    service.rebuild()
    service.request_refresh()
    return ok(service.settings.as_dict())


def _reconcile_accounts(settings, wanted: list[dict]) -> None:
    """Make the stored account list match ``wanted`` (add / remove / rename /
    enable-disable).  Mirrors what the desktop settings window can do."""
    current = {(a["provider"], a["id"]): a for a in settings.accounts()}
    wanted_map: dict[tuple[str, str], dict] = {}
    for acc in wanted:
        key = (acc["provider"], acc["id"])
        if key in wanted_map:
            raise ApiError(400, "VALIDATION_ERROR",
                           f"duplicate account {key[0]}/{key[1]}",
                           {"key": list(key)})
        wanted_map[key] = acc

    for (provider, account_id) in set(current) - set(wanted_map):
        settings.remove_account(provider, account_id)
    for (provider, account_id), acc in wanted_map.items():
        if (provider, account_id) not in current:
            # Reject unknown providers instead of persisting a stuck account
            # that can never be monitored (stray "openai" case).
            from usage_monitor.providers import provider_info

            if provider not in provider_info():
                raise ApiError(
                    400, "VALIDATION_ERROR",
                    f"unknown provider '{provider}' — supported: "
                    f"{', '.join(sorted(provider_info()))}",
                    {"provider": provider})
            ok_add = settings.add_account(
                provider, account_id,
                acc.get("name") or provider, bool(acc.get("enabled", True)))
            if not ok_add:
                raise ApiError(
                    400, "VALIDATION_ERROR",
                    f"invalid account id '{account_id}' for provider "
                    f"'{provider}' (allowed: letters, digits, '-', '_')",
                    {"provider": provider, "id": account_id})
        else:
            if acc.get("name") is not None:
                settings.set_account_name(provider, account_id, acc["name"])
            settings.set_account_enabled(provider, account_id,
                                         bool(acc.get("enabled", True)))
