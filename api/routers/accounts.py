"""Account & credential endpoints.

These restore the desktop settings window's account capabilities that the
web UI (settings page) intentionally left out:

- ``POST /api/accounts``            add an account, optionally with its API
                                    key stored into the local credential
                                    store in one step (the "more models"
                                    / onboarding flow),
- ``GET  /api/accounts/credentials`` per-account credential status (boolean
                                    ONLY — the key itself never leaves the
                                    local credential store),
- ``PUT  /api/accounts/.../credential`` set the credential for one account,
- ``DELETE /api/accounts/.../credential`` clear it,
- ``PUT  /api/accounts/.../active``  make one account the current account of
                                    its provider ("设为当前" from the desktop
                                    settings window).

Security contract (same as the desktop app): credentials are written only
into ``usage_monitor.credentials`` (a locally ACL-restricted file), never
into settings.json, snapshots, logs or any API response.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field

from ..deps import get_service
from ..envelope import ApiError, ok
from ..service import AUMService
from usage_monitor.credentials import (
    delete_credential,
    has_credential,
    set_credential,
)

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def credential_key(provider: str, account_id: str) -> str:
    """Canonical credential key — the same scheme the desktop app uses
    (see usage_monitor.gui.controller.UsageController)."""
    pid = provider.upper().replace("-", "_")
    aid = str(account_id).upper().replace("-", "_")
    return f"AUM_{pid}_{aid}_KEY"


def _account_exists(settings, provider: str, account_id: str) -> bool:
    return any(a.get("provider") == provider
               and a.get("id") == account_id
               for a in settings.accounts())


class AddAccountBody(BaseModel):
    model_config = {"extra": "forbid"}

    provider: str = Field(min_length=1, max_length=64)
    id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=64)
    enabled: bool = True
    credential: str | None = None


class SetCredentialBody(BaseModel):
    value: str = Field(min_length=1, max_length=8192)


@router.post("")
def add_account(body: AddAccountBody,
                service: AUMService = Depends(get_service)):
    """Add one account (optionally with its key) and rebuild providers.

    ``id`` and ``name`` are optional: an empty id defaults to ``main`` (the
    conventional single-account id) and an empty name falls back to the
    provider's display name — the id/name fields carry no meaning for most
    providers, so requiring them only added friction.
    """
    settings = service.settings
    from usage_monitor.providers import provider_info
    if body.provider not in provider_info():
        raise ApiError(
            400, "VALIDATION_ERROR",
            f"unknown provider '{body.provider}' — supported: "
            f"{', '.join(sorted(provider_info()))}",
            {"provider": body.provider})
    from usage_monitor.settings import _normalize_account_id
    raw_id = (body.id or "").strip()
    account_id = _normalize_account_id(raw_id) or "main"
    provider_display = provider_info()[body.provider].get("name") or body.provider
    name = (body.name or "").strip() or account_id or provider_display
    if not settings.add_account(body.provider, account_id, name, body.enabled):
        raise ApiError(
            400, "VALIDATION_ERROR",
            f"invalid or duplicate account '{body.provider}/{account_id}'",
            {"provider": body.provider, "id": account_id})
    if body.credential and body.credential.strip():
        if not set_credential(credential_key(body.provider, account_id),
                              body.credential):
            # Roll the account back so the UI never shows a half-added state.
            settings.remove_account(body.provider, account_id)
            raise ApiError(500, "CREDENTIAL_STORE_ERROR",
                           "credential store write failed")
    service.rebuild()
    service.request_refresh()
    return ok({
        "provider": body.provider,
        "account_id": account_id,
        "name": name,
        "enabled": body.enabled,
        "has_credential": bool(body.credential and body.credential.strip()),
    })


@router.get("/credentials")
def list_credential_status(service: AUMService = Depends(get_service)):
    """Per-account credential presence — booleans only, never values."""
    accounts = []
    for acc in service.settings.accounts():
        provider = str(acc.get("provider", ""))
        account_id = str(acc.get("id", ""))
        accounts.append({
            "provider": provider,
            "account_id": account_id,
            "has_credential": has_credential(credential_key(provider,
                                                            account_id)),
        })
    return ok({"accounts": accounts})


@router.put("/{provider}/{account_id}/credential")
def set_account_credential(
        provider: str = Path(..., min_length=1, max_length=64),
        account_id: str = Path(..., min_length=1, max_length=64),
        body: SetCredentialBody = None,
        service: AUMService = Depends(get_service),
):
    if not _account_exists(service.settings, provider, account_id):
        raise ApiError(404, "NOT_FOUND",
                       f"account '{provider}/{account_id}' not found")
    if not set_credential(credential_key(provider, account_id), body.value):
        raise ApiError(500, "CREDENTIAL_STORE_ERROR",
                       "credential store write failed")
    service.request_refresh()
    return ok({
        "provider": provider,
        "account_id": account_id,
        "has_credential": True,
    })


@router.delete("/{provider}/{account_id}/credential")
def clear_account_credential(
        provider: str = Path(..., min_length=1, max_length=64),
        account_id: str = Path(..., min_length=1, max_length=64),
        service: AUMService = Depends(get_service),
):
    if not _account_exists(service.settings, provider, account_id):
        raise ApiError(404, "NOT_FOUND",
                       f"account '{provider}/{account_id}' not found")
    delete_credential(credential_key(provider, account_id))
    service.request_refresh()
    return ok({
        "provider": provider,
        "account_id": account_id,
        "has_credential": False,
    })


@router.put("/{provider}/{account_id}/active")
def set_active_account(
        provider: str = Path(..., min_length=1, max_length=64),
        account_id: str = Path(..., min_length=1, max_length=64),
        service: AUMService = Depends(get_service),
):
    """Make one account the "current" account of its provider (desktop
    settings window: 设为当前)."""
    if not _account_exists(service.settings, provider, account_id):
        raise ApiError(404, "NOT_FOUND",
                       f"account '{provider}/{account_id}' not found")
    service.settings.set_active_account(provider, account_id)
    service.rebuild()
    service.request_refresh()
    return ok({
        "provider": provider,
        "account_id": account_id,
        "active": True,
    })