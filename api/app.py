"""FastAPI application factory for the AI Usage Monitor REST API."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .envelope import register_error_handlers
from .routers import accounts, alerts, services, settings, statistics, system
from .service import AUMService
from .static import mount_static

log = logging.getLogger(__name__)


def _parse_cors_origins(raw: str | None) -> list[str]:
    if not raw:
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


def create_app(config_path: str | None = None,
               settings_file: str | None = None,
               auto_refresh: bool = True,
               cors_origins: str | None = None) -> FastAPI:
    """Build the API application.

    ``config_path`` / ``settings_file`` override config.json / the
    user settings file (used by tests and portable deployments).
    ``cors_origins``: comma-separated origins for browser frontends
    (default "*", restrict via env AUM_API_CORS_ORIGINS).
    """
    service = AUMService(config_path=config_path,
                         settings_file=settings_file,
                         auto_refresh=auto_refresh)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ARG001
        log.info("AI Usage Monitor API %s started", __version__)
        yield
        service.stop()
        log.info("AI Usage Monitor API stopped")

    app = FastAPI(
        title="AI Usage Monitor API",
        version=__version__,
        description=(
            "Headless REST backend for the AI Usage Monitor: status, "
            "balance and usage of OpenCode Go/Zen, ChatGPT Codex, DeepSeek, "
            "OpenRouter and Moonshot, plus alert and settings management. "
            "Unified envelope: {ok, data, error}."
        ),
        lifespan=lifespan,
    )
    app.state.service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "PUT", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    register_error_handlers(app)
    app.include_router(system.router)
    app.include_router(services.router)
    app.include_router(statistics.router)
    app.include_router(settings.router)
    app.include_router(alerts.router)
    app.include_router(accounts.router)
    # Catch-all SPA (added last): GET / and every non-API path serve the
    # bundled frontend; API routes above keep precedence.
    mount_static(app)
    return app
