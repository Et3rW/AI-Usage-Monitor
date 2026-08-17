"""Live smoke test: start a real HTTP server, call every endpoint over the
socket, verify the unified envelope and the error format, then exit.

Used by ``python -m api --smoke`` and documented in README_API.md.  The
service state (settings) is isolated in a temporary directory so the user's
real settings are never touched.
"""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request

from fastapi import FastAPI

CHECKS: list[tuple[str, str, str, dict | None, int, callable]] = []


def _check(name: str, method: str, path: str, body: dict | None,
           expected_status: int, verify) -> None:
    CHECKS.append((name, method, path, body, expected_status, verify))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _request(base: str, method: str, path: str,
             body: dict | None) -> tuple[int, dict]:
    url = f"{base}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def run_smoke(app: FastAPI) -> int:
    from usage_monitor.cache import clear_rate_limiters

    # Isolate credentials/config so the smoke run never touches the user's
    # real credential store or a stray config.json / env file.
    fd, creds = tempfile.mkstemp(suffix=".env")
    os.close(fd)
    os.environ["AUM_CREDENTIALS_FILE"] = creds
    os.environ.pop("AUM_CONFIG", None)
    os.environ.pop("AUM_ENV_FILE", None)
    for key in ("AUM_OPENCODE_GO_MAIN_KEY", "AUM_OPENCODE_ZEN_MAIN_KEY",
                "AUM_DEEPSEEK_MAIN_KEY", "AUM_OPENROUTER_MAIN_KEY",
                "AUM_MOONSHOT_MAIN_KEY", "AUM_CODEX_MAIN_KEY",
                "OPENCODE_GO_API_KEY", "OPENCODE_API_KEY",
                "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY",
                "MOONSHOT_API_KEY", "CODEX_ACCESS_TOKEN"):
        os.environ.pop(key, None)

    # The smoke exercise refreshes more than once; ignore the per-provider
    # min-interval throttle that a previous refresh recorded.
    clear_rate_limiters()

    import uvicorn

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True,
                              name="aum-api-smoke-server")
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        print("SMOKE FAIL: server did not start")
        return 1
    base = f"http://127.0.0.1:{port}"

    _check("health", "GET", "/health", None, 200,
           lambda d: d["data"]["status"] == "ok")
    _check("info", "GET", "/api/info", None, 200,
           lambda d: "endpoints" in d["data"])
    _check("providers registry", "GET", "/api/providers", None, 200,
           lambda d: "opencode-go" in d["data"]["providers"])
    _check("refresh", "POST", "/api/refresh", None, 200,
           lambda d: "records" in d["data"])
    _check("services (no creds)", "GET", "/api/services", None, 200,
           lambda d: isinstance(d["data"]["services"], list)
                     and all("status" in s for s in d["data"]["services"]))
    _check("statistics", "GET", "/api/statistics", None, 200,
           lambda d: "summary" in d["data"]
                     and "usage" in d["data"])
    _check("settings GET", "GET", "/api/settings", None, 200,
           lambda d: "thresholds" in d["data"])
    _check("settings PUT valid", "PUT", "/api/settings",
           {"display_mode": "percent", "thresholds": {"opencode-go.5h": 15}},
           200, lambda d: d["data"]["display_mode"] == "percent"
                          and d["data"]["thresholds"]["opencode-go.5h"] == 15)
    _check("alerts", "GET", "/api/alerts", None, 200,
           lambda d: set(d["data"]) >= {"enabled", "cooldown_minutes",
                                        "active", "history"})
    _check("unknown field rejected", "PUT", "/api/settings",
           {"api_key": "SECRET"}, 422,
           lambda d: d["error"]["code"] == "VALIDATION_ERROR")
    _check("not found", "GET", "/api/nope", None, 404,
           lambda d: d["error"]["code"] == "NOT_FOUND")
    _check("method not allowed", "DELETE", "/api/settings", None, 405,
           lambda d: d["error"]["code"] == "METHOD_NOT_ALLOWED")
    _check("unknown provider filter", "GET", "/api/services?provider=nope",
           None, 404, lambda d: d["error"]["code"] == "NOT_FOUND")

    failures = 0
    for name, method, path, body, expected, verify in CHECKS:
        try:
            status, payload = _request(base, method, path, body)
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL {name:34s} {path:40s} request error: {e}")
            failures += 1
            continue
        # Unified envelope: ok must be True for 2xx, False for 4xx/5xx.
        ok_flag = payload.get("ok") == (status < 400)
        if status != expected or not ok_flag:
            print(f"  FAIL {name:34s} {path:40s} expected {expected}, "
                  f"got {status} ok={payload.get('ok')}")
            failures += 1
            continue
        if verify is not None:
            try:
                ok_flag = verify(payload)
            except Exception as e:  # noqa: BLE001
                ok_flag = False
                print(f"    verify error: {e}")
            if not ok_flag:
                print(f"  FAIL {name:34s} {path:40s} payload verify failed: "
                      f"{json.dumps(payload)[:200]}")
                failures += 1
                continue
        print(f"  ok   {name:34s} {path:40s} -> {status}")

    server.should_exit = True
    thread.join(timeout=10)
    if failures:
        print(f"SMOKE FAIL: {failures} check(s) failed")
        return 1
    print("SMOKE OK: all live-endpoint checks passed")
    return 0
