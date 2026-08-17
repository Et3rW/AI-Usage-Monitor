"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from .service import AUMService


def get_service(request: Request) -> AUMService:
    """The single AUMService instance created by ``create_app``."""
    return request.app.state.service
