"""GET /api/services — status, balance and usage per (provider, account).

Built from the latest refresh snapshot: one entry per monitored service,
each with its health ``status`` (ok | warning | error | unavailable |
disabled) and the normalized usage/balance records for that account.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import get_service
from ..envelope import ApiError, ok
from ..service import AUMService

router = APIRouter(prefix="/api/services", tags=["services"])


@router.get("")
def list_services(
    provider: str | None = Query(
        default=None,
        description="Filter by provider id, e.g. ?provider=deepseek"),
    service: AUMService = Depends(get_service),
):
    snap = service.snapshot()
    records_by_key: dict[tuple[str, str], list[dict]] = {}
    for r in snap["records"]:
        records_by_key.setdefault(
            (r["provider"], r.get("account_id", "main")), []).append(r)

    services = []
    for p in snap["providers"]:
        if provider and p["id"] != provider:
            continue
        key = (p["id"], p.get("account_id", "main"))
        services.append({
            "provider": p["id"],
            "account_id": p.get("account_id", "main"),
            "account": p["account"],
            "enabled": bool(p.get("enabled")),
            "status": p["status"],
            "error": p.get("error"),
            "records": records_by_key.get(key, []),
        })

    if provider and not services:
        raise ApiError(404, "NOT_FOUND",
                       f"no service matches provider '{provider}'",
                       {"provider": provider})

    return ok({
        "updated_at": snap["updated_at"],
        "refresh": snap["refresh"],
        "services": services,
    })
