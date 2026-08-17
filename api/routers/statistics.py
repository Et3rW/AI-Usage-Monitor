"""GET /api/statistics — aggregate health/usage metrics over the snapshot."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import get_service
from ..envelope import ok
from ..service import AUMService

router = APIRouter(prefix="/api/statistics", tags=["statistics"])


@router.get("")
def get_statistics(service: AUMService = Depends(get_service)):
    return ok(service.statistics())
