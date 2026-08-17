"""CLI entry point for the API server: ``python -m api``.

    python -m api                          # 127.0.0.1:8000, auto-refresh on
    python -m api --host 0.0.0.0 --port 9000
    python -m api --settings-file tmp/settings.json --no-auto-refresh
    python -m api --smoke                  # start, hit every endpoint, exit
"""

from __future__ import annotations

import argparse
import os
import sys

from .app import create_app


def _parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="aum-api",
        description="AI Usage Monitor REST API server (headless backend).",
    )
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8000,
                    help="bind port (default 8000)")
    ap.add_argument("--config", default=None,
                    help="path to JSON config file (or $AUM_CONFIG)")
    ap.add_argument("--settings-file", default=None,
                    help="settings.json path (default %%LOCALAPPDATA%%\\AIUsageMonitor\\settings.json)")
    ap.add_argument("--refresh", type=float, default=None, metavar="SECONDS",
                    help="override auto-refresh interval (>= 15s)")
    ap.add_argument("--no-auto-refresh", action="store_true",
                    help="disable the background refresh loop")
    ap.add_argument("--cors-origins", default=None,
                    help="comma-separated allowed CORS origins (default *)")
    ap.add_argument("--log-level", default="info",
                    choices=("debug", "info", "warning", "error"))
    ap.add_argument("--smoke", action="store_true",
                    help="self-test: start the server, exercise the main "
                         "endpoints and error handling, then exit")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    if args.smoke:
        from .smoke import run_smoke

        settings_file = args.settings_file
        if not settings_file:
            # Isolate the smoke run from the user's real settings.
            import tempfile

            fd, settings_file = tempfile.mkstemp(
                prefix="aum-api-smoke-", suffix=".json")
            os.close(fd)
            with open(settings_file, "w", encoding="utf-8") as fh:
                fh.write("{}")
        app = create_app(
            config_path=args.config,
            settings_file=settings_file,
            # The smoke test drives refreshes explicitly (no background
            # loop, so POST /api/refresh can never race it).
            auto_refresh=False,
            cors_origins=args.cors_origins or os.environ.get("AUM_API_CORS_ORIGINS"),
        )
        return run_smoke(app)

    import uvicorn

    app = create_app(
        config_path=args.config,
        settings_file=args.settings_file,
        auto_refresh=not args.no_auto_refresh,
        cors_origins=args.cors_origins or os.environ.get("AUM_API_CORS_ORIGINS"),
    )
    if args.refresh is not None:
        app.state.service.settings.refresh_interval = max(15.0, args.refresh)
    uvicorn.run(app, host=args.host, port=args.port,
                log_level=args.log_level)
    return 0


if __name__ == "__main__":
    sys.exit(main())
