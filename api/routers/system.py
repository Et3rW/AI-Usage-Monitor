"""System endpoints: root info, health check, providers registry, refresh."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import __version__
from ..deps import get_service
from ..envelope import ApiError, ok
from ..service import AUMService, RefreshBusy
from ..service import ALERT_HISTORY_LIMIT

router = APIRouter(tags=["system"])


@router.get("/api/info")
def info(service: AUMService = Depends(get_service)):
    """Service information (moved from ``GET /``: in the desktop build the
    root path serves the bundled frontend page)."""
    return ok({
        "name": "AI Usage Monitor API",
        "version": __version__,
        "endpoints": [
            "GET  /health",
            "GET  /api/info",
            "GET  /api/services",
            "GET  /api/statistics",
            "GET  /api/settings",
            "PUT  /api/settings",
            "GET  /api/alerts",
            "POST /api/refresh",
            "GET  /api/providers",
        ],
        "docs": "/docs",
        "uptime_seconds": int(service.uptime_seconds),
    })


@router.get("/health")
def health(service: AUMService = Depends(get_service)):
    return ok({
        "status": "ok",
        "version": __version__,
        "service_ready": True,
        "refresh": service.refresh_info(),
    })


@router.post("/api/refresh")
def trigger_refresh(service: AUMService = Depends(get_service)):
    """Run one synchronous refresh of every enabled provider (isolated:
    a failing provider never affects the others).  Returns the fresh
    snapshot."""
    try:
        snap = service.refresh()
    except RefreshBusy as e:
        raise ApiError(409, "CONFLICT", str(e)) from e
    return ok({
        "updated_at": snap["updated_at"],
        "refresh": snap["refresh"],
        "records": len(snap["records"]),
        "failures": len(snap["failures"]),
    })


@router.get("/api/providers")
def list_providers(service: AUMService = Depends(get_service)):
    """Registry metadata for every registered provider (display names,
    resources, threshold defaults, credential hint and env-var NAMES — never
    credential values)."""
    info = service.registered_providers()
    return ok({
        "providers": info,
        "alert_history_limit": ALERT_HISTORY_LIMIT,
    })
