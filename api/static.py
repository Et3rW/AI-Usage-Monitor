"""Static frontend serving for the single-exe desktop app.

Serves the built React frontend (the ``web/`` directory) at ``GET /`` and at
every non-API path, with SPA fallback to ``index.html`` so client-side
routes (``/services``, ``/statistics``, ...) work on refresh.

Routing contract:

- API routes (``/health``, ``/api/*``, ``/docs``, ``/openapi.json``) are
  registered *before* this catch-all and therefore keep precedence;
- unknown ``/api/*`` paths still return the unified JSON 404 envelope
  (the frontend must never silently get an HTML page for an API miss);
- every other path serves a real file from ``web/`` when present, else
  falls back to ``index.html``.

The directory is resolved through ``AUM_WEB_DIR`` when set, otherwise from
the PyInstaller bundle (``sys._MEIPASS/web``) or the repository root
(``<repo>/web``) in development.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .envelope import ApiError

log = logging.getLogger(__name__)

WEB_DIR_NAME = "web"


def web_dir() -> Path:
    """Resolve the frontend build directory (may not exist)."""
    override = os.environ.get("AUM_WEB_DIR")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / WEB_DIR_NAME


def mount_static(app: FastAPI) -> None:
    """Register the SPA catch-all.  Call AFTER ``include_router(...)`` so
    every API route keeps precedence.  No-op when the web directory or
    ``index.html`` is missing."""
    root = web_dir()
    if not root.is_dir():
        log.warning("frontend directory %s not found; static serving disabled",
                    root)
        return
    index = root / "index.html"
    if not index.is_file():
        log.warning("index.html missing in %s; static serving disabled", root)
        return

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        # Keep the unified API error envelope for unknown API routes.
        if full_path.startswith("api/"):
            raise ApiError(404, "NOT_FOUND", f"route not found: /{full_path}")
        if full_path:
            candidate = (root / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
        return FileResponse(index)

    log.info("serving frontend from %s at / (SPA fallback)", root)
