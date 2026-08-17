"""GET /api/alerts — alert engine configuration, active items, history."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import get_service
from ..envelope import ok
from ..service import AUMService

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
def get_alerts(service: AUMService = Depends(get_service)):
    return ok(service.alerts_state())
