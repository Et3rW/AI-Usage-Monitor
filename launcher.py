"""Desktop entry point of the AI Usage Monitor (web shell).

Bundles the REST API backend (``api/`` + ``usage_monitor/``) and the
frontend (``web/``) into ONE process and presents it as a **native desktop
window** (Edge WebView2).  This is the official app's functionality with the
web (Pi rebuild) UI:

1. builds the FastAPI app (API routes + static frontend at ``/``),
2. picks a free port starting at 8000 (falls forward if busy),
3. runs uvicorn on a background thread,
4. waits for ``/health`` to answer,
5. starts the system tray icon (hover tooltip / live menu / notifications —
   restored official behavior) unless ``--no-tray``,
6. opens a native desktop window hosting ``http://127.0.0.1:<port>``.

Closing the window minimizes to the tray and keeps running when the
"minimize to tray" setting is on (restored official behavior); quitting via
the tray menu exits the whole app.  ``--no-tray`` keeps the original
quit-on-close behavior, ``--minimized`` starts hidden (autostart),
``--smoke-test`` verifies services without showing a window.

Run directly with ``python launcher.py`` in development, or packaged by
PyInstaller (see AIUsageMonitor.spec).
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import logging
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from api.app import create_app

DEFAULT_PORT = 8000
MAX_PORT_TRIES = 10
STARTUP_TIMEOUT_SECONDS = 30

# Desktop window size (device-independent pixels).
WINDOW_WIDTH = 1320
WINDOW_HEIGHT = 860
WINDOW_MIN_WIDTH = 980
WINDOW_MIN_HEIGHT = 640

log = logging.getLogger("aum.desktop")


def _setup_logging() -> None:
    handlers: list[logging.Handler] = []
    # A windowed (no-console) exe has sys.stdout/sys.stderr set to None;
    # only attach a console handler when one actually exists.
    if sys.stdout is not None or sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    for base in (os.environ.get("LOCALAPPDATA"), tempfile.gettempdir()):
        if not base:
            continue
        try:
            log_dir = Path(base) / "AIUsageMonitor"
            log_dir.mkdir(parents=True, exist_ok=True)
            handlers.append(
                logging.FileHandler(log_dir / "desktop.log", encoding="utf-8"))
            break
        except OSError:
            continue
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
    )


def _already_running() -> bool:
    """Single-instance guard via a named mutex (best-effort), same contract
    as the official desktop app.  ``AUM_INSTANCE_MUTEX`` overrides the name
    (tests / CI parallel smoke runs)."""
    name = os.environ.get("AUM_INSTANCE_MUTEX") or "Local\\AIUsageMonitor"
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, name)
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return True
        globals()["_MUTEX_HANDLE"] = handle  # keep alive for process lifetime
        return False
    except Exception:  # noqa: BLE001 - guard is best-effort
        return False


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _pick_port(host: str, start: int) -> int | None:
    for port in range(start, start + MAX_PORT_TRIES):
        if _port_free(host, port):
            return port
    return None


def _health_ok(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(
                f"{base_url}/health", timeout=2) as resp:
            return resp.status == 200
    except OSError:
        return False


def _serve(app, host: str, port: int):
    """Run uvicorn on a daemon thread; returns (server, thread)."""
    import uvicorn

    # log_config=None: uvicorn logs through the root logger (desktop.log,
    # no stderr in a windowed build); access_log=False: no per-request spam.
    config = uvicorn.Config(app, host=host, port=port,
                            log_config=None, access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True,
                              name="aum-uvicorn")
    thread.start()
    return server, thread


def _wait_ready(server, thread, base_url: str) -> bool:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if server.should_exit or not thread.is_alive():
            log.error("server thread exited before becoming ready")
            return False
        if _health_ok(base_url):
            return True
        time.sleep(0.25)
    log.error("server did not answer /health within %ds",
              STARTUP_TIMEOUT_SECONDS)
    return False


# The pywebview window object when the pywebview path is used (window
# control goes through its API instead of desktop_window.host_control).
_wv_window = None
_WINDOW_TITLE = "AI Usage Monitor"

# Quick-view (low left-click) mini window: a small frameless webview docked
# near the tray that shows the per-service summary.  Created hidden at
# startup, shown/moved/hidden from the tray thread via pywebview (verified
# thread-safe).  Its title differs from the main window so window lookup by
# title never confuses the two.
_mini_window = None
_MINI_TITLE = "AI Usage Monitor 速览"
_MINI_WIDTH = 310
_MINI_HEIGHT = 420
_MINI_MARGIN = 24          # gap from the screen corner
_MINI_BOTTOM_OFFSET = 110  # keep above the taskbar / tray

# Win32 primitives for direct window control from tray threads.  This never
# depends on pythonnet/.NET dispatch, so the tray keeps working even if the
# embedded webview's Python callbacks are starved.
_user32 = ctypes.windll.user32


def _find_window_hwnd(include_hidden: bool = False) -> int | None:
    """Top-level app window handle by title + WinForms class name.

    FindWindowW(title) is NOT enough: the embedded WebView2 spawns its own
    "Windows.Internal.Shell.TabProxyWindow" / "Chrome_WidgetWin_1" top-level
    windows with the same title.  The real pywebview window is the
    WinForms10.* one — enumerate and match on both.  ``include_hidden``
    also matches minimized-to-tray (hidden) windows — needed by Quit so a
    swallowed WM_CLOSE is not mistaken for a real exit."""
    from ctypes import wintypes

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND,
                                     wintypes.LPARAM)
    results: list[int] = []

    @WNDENUMPROC
    def _cb(hwnd, _lparam):  # noqa: ANN001 - ctypes callback signature
        try:
            if not include_hidden and not _user32.IsWindowVisible(hwnd):
                return True
            title = ctypes.create_unicode_buffer(256)
            _user32.GetWindowTextW(hwnd, title, 256)
            if title.value != _WINDOW_TITLE:
                return True
            cls = ctypes.create_unicode_buffer(256)
            _user32.GetClassNameW(hwnd, cls, 256)
            if cls.value.startswith("WindowsForms10"):
                results.append(hwnd)
                return False  # stop: found the app window
        except Exception:  # noqa: BLE001 - enumeration is best-effort
            pass
        return True

    try:
        _user32.EnumWindows(_cb, 0)
    except Exception:  # noqa: BLE001 - cosmetic
        pass
    return results[0] if results else None


def _win32_show(hwnd: int, visible: bool) -> None:
    _user32.ShowWindow(hwnd, 5 if visible else 0)  # SW_SHOW / SW_HIDE
    if visible:
        try:
            _user32.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001 - cosmetic
            pass


def _window_visible(hwnd: int) -> bool:
    return bool(_user32.IsWindowVisible(hwnd))


def _window_control(action: str, payload: str | None = None) -> bool:
    """Drive the open desktop window from tray threads.

    Primary path: pywebview's own API when the window was created by
    pywebview — a Win32 ``ShowWindow`` cannot reliably restore a window
    that pywebview hid with ``form.Hide()`` (the two mechanisms disagree
    about the .NET visible state and the failure is silent, which is the
    tray "账户与凭据" navigation bug).  Falls back to Win32 window
    messages / ctypes APIs, which keep working regardless of the embedded
    webview implementation; navigation itself uses pywebview first.
    """
    hwnd = _find_window_hwnd()
    if action == "navigate" and payload:
        if _wv_window is not None:
            try:
                _wv_window.load_url(payload)
                log.info("tray: navigated window to %s", payload)
                return True
            except Exception as exc:  # noqa: BLE001 - try the next path
                log.warning("pywebview load_url failed: %s", exc)
        try:
            import desktop_window

            return desktop_window.host_control("navigate", payload)
        except Exception:  # noqa: BLE001 - no ctypes window
            pass
        return False
    if action == "quit":
        hwnd = _find_window_hwnd(include_hidden=True) or hwnd
        if hwnd:
            # Graceful path first: WM_CLOSE.  When minimize-to-tray is on
            # the closing handler swallows it (window just hides) — in that
            # case (and if the window is wedged) force-exit this process:
            # os._exit() is the ONLY reliable end for the onefile EXE
            # (the PyInstaller bootloader collects the child automatically;
            # an external DestroyWindow leaves the .NET window object alive).
            _user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            min_interval = 1.0
            for _ in range(4):
                import time as _t
                _t.sleep(min_interval)
                if _find_window_hwnd(include_hidden=True) is None:
                    return True
            log.warning("Quit: window did not close — force-exiting")
            os._exit(0)  # noqa: PLR1722 - reliable process end
            return True
        return False
    if action in ("show", "hide", "toggle"):
        # pywebview owns the window (see docstring): hide-to-tray uses
        # form.Hide(), so re-showing must go through the same API.
        if _wv_window is not None:
            try:
                if action == "toggle":
                    if _find_window_hwnd() is not None:
                        _wv_window.hide()
                        action = "hide"
                    else:
                        _wv_window.show()
                        action = "show"
                elif action == "show":
                    _wv_window.show()
                elif action == "hide":
                    _wv_window.hide()
                log.info("tray: window %s via pywebview", action)
                return True
            except Exception as exc:  # noqa: BLE001 - fall back to Win32
                log.warning("pywebview %s failed (%s) — Win32 fallback",
                            action, exc)
        # Re-find with include_hidden: after close-to-tray the window is
        # hidden, so the visible-only lookup would never find it and the
        # user could not reopen the panel from the tray.
        hwnd = _find_window_hwnd(include_hidden=True) or hwnd
    if hwnd is None:
        # No window yet: fall back to the pywebview/ctypes API paths.
        try:
            import desktop_window

            return desktop_window.host_control(action, payload)
        except Exception:  # noqa: BLE001 - no window is open
            return False
    if action == "toggle":
        _win32_show(hwnd, not _window_visible(hwnd))
    elif action == "show":
        _win32_show(hwnd, True)
    elif action == "hide":
        _win32_show(hwnd, False)
    else:
        return False
    return True


def _navigate_or_fallback(cmd: str, url: str) -> None:
    """Navigate the desktop window to ``url``; open the default browser if
    the window is not available (so a tray menu click always reacts)."""
    if _window_control("navigate", url):
        return
    log.warning("tray %r: navigation to %s failed — opening browser", cmd, url)
    try:
        webbrowser.open(url)
    except Exception as exc:  # noqa: BLE001 - tray must survive
        log.warning("tray %r: browser fallback failed: %s", cmd, exc)


# -- quick-view mini window ----------------------------------------------
_last_activate = 0.0
_click_job: "threading.Timer | None" = None


# Win32 styles/flags for the quick-view panel (used via ctypes below).
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080   # no taskbar button / no Alt+Tab entry
_WS_EX_TOPMOST = 0x00000008
_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOACTIVATE = 0x0010
_SWP_SHOWWINDOW = 0x0040
_SWP_FRAMECHANGED = 0x0020
_PANEL_AUTO_HIDE_SECONDS = 45.0
# Extra time the quick view stays open after the cursor leaves the panel /
# tray region (official preview liked a short lingering; user requested +1s).
_PANEL_LEAVE_GRACE_SECONDS = 1.0


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _ensure_win32_protos() -> None:
    """Set 64-bit-safe argument/return types once for the Win32 calls used
    by the quick-view panel (handle values / LONG_PTR must not truncate)."""
    u = _user32
    u.FindWindowW.restype = wintypes.HWND
    u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    u.IsWindowVisible.restype = wintypes.BOOL
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int,
                                    ctypes.c_ssize_t]
    u.SetWindowPos.restype = wintypes.BOOL
    u.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    ]
    u.GetWindowRect.restype = wintypes.BOOL
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    u.GetCursorPos.restype = wintypes.BOOL
    u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]


def _mini_hwnd() -> int | None:
    """HWND of the quick-view window, or None (hidden or missing)."""
    _ensure_win32_protos()
    try:
        hwnd = _user32.FindWindowW(None, _MINI_TITLE)
        return hwnd or None
    except Exception:  # noqa: BLE001 - cosmetic
        return None


def _panel_win32_present() -> None:
    """Make the quick view a true overlay: no taskbar button, always on
    top, positioned above the tray with the CURRENT screen size (the old
    pywebview ``move`` used stale coordinates and could drop the panel off
    the visible desktop on multi-monitor / DPI changes)."""
    hwnd = _mini_hwnd()
    if hwnd is None:
        return
    try:
        # tool-window style: never show in the taskbar / Alt+Tab
        ex = _user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
        _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE,
                                  ex | _WS_EX_TOOLWINDOW | _WS_EX_TOPMOST)
        rect = _RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w = max(1, rect.right - rect.left)
        h = max(1, rect.bottom - rect.top)
        sw = _user32.GetSystemMetrics(0)
        sh = _user32.GetSystemMetrics(1)
        x = max(0, sw - w - _MINI_MARGIN)
        y = max(0, sh - h - _MINI_BOTTOM_OFFSET)
        _user32.SetWindowPos(hwnd, _HWND_TOPMOST, x, y, 0, 0,
                             _SWP_NOSIZE | _SWP_NOACTIVATE |
                             _SWP_SHOWWINDOW | _SWP_FRAMECHANGED)
        log.info("quick view repositioned to (%d, %d) on %dx%d", x, y, sw, sh)
    except Exception as exc:  # noqa: BLE001 - cosmetic
        log.warning("quick view win32 setup failed: %s", exc)


def _mini_hwnd_visible() -> bool:
    """True when the quick-view window is currently shown (Win32 check —
    pywebview's ``hidden`` attribute does not track runtime visibility)."""
    try:
        hwnd = _mini_hwnd()
        return bool(hwnd and _user32.IsWindowVisible(hwnd))
    except Exception:  # noqa: BLE001 - cosmetic
        return False


def _panel_auto_hide_watchdog() -> None:
    """Official-behavior auto-dismiss: keep the overlay while the cursor is
    on the panel OR in the tray region (bottom-right — a left-click on the
    tray sits there, so it must not vanish instantly), hide once the cursor
    leaves both, with a hard timeout so it never lingers."""
    start = time.monotonic()
    grace_until = start + 1.5       # let the user see/focus it first
    deadline = start + _PANEL_AUTO_HIDE_SECONDS
    leaving_at: float | None = None  # when the cursor left (hide after +1s)
    while True:
        now = time.monotonic()
        if now >= deadline:
            _hide_mini()
            return
        if now >= grace_until:
            on_surface = False
            try:
                hwnd = _mini_hwnd()
                if hwnd is None:
                    return
                rect = _RECT()
                _user32.GetWindowRect(hwnd, ctypes.byref(rect))
                pt = wintypes.POINT()
                if _user32.GetCursorPos(ctypes.byref(pt)):
                    on_surface = ((rect.left <= pt.x <= rect.right
                                   and rect.top <= pt.y <= rect.bottom)
                                  or _cursor_in_tray_region(pt))
            except Exception:  # noqa: BLE001 - cosmetic
                pass
            if not _mini_hwnd_visible():
                return
            if on_surface:
                leaving_at = None
            elif leaving_at is None:
                leaving_at = now  # cursor left: linger 1 s more before hiding
            elif now - leaving_at >= _PANEL_LEAVE_GRACE_SECONDS:
                _hide_mini()
                return
        time.sleep(0.1)


def _cursor_in_tray_region(pt) -> bool:
    """Approximate the system tray area: bottom-right corner block of the
    primary screen (the taskbar may be bottom/right; cover both)."""
    try:
        sw = _user32.GetSystemMetrics(0)
        sh = _user32.GetSystemMetrics(1)
        margin = 300
        return (pt.x >= sw - margin and pt.y >= sh - 140)
    except Exception:  # noqa: BLE001 - cosmetic
        return False


def _show_quickpanel() -> None:
    """Left single-click on the tray icon: toggle the quick-view overlay."""
    global _mini_window
    if _mini_window is None:
        return
    if _mini_hwnd_visible():
        _hide_mini()
        return
    try:
        _mini_window.show()
        _panel_win32_present()
        try:
            _mini_window.evaluate_js("load()")  # refresh the summary
        except Exception:  # noqa: BLE001 - page refreshes on its own timer
            pass
        threading.Thread(target=_panel_auto_hide_watchdog,
                         name="aum-quickview-watchdog", daemon=True).start()
        log.info("quick view shown")
    except Exception as exc:  # noqa: BLE001 - cosmetic
        log.warning("quick view show failed: %s", exc)


def _hide_mini() -> None:
    global _mini_window
    if _mini_window is None:
        return
    try:
        _mini_window.hide()
    except Exception:  # noqa: BLE001 - cosmetic
        pass


def _toggle_main_window() -> None:
    _hide_mini()
    _window_control("toggle")


def _handle_activate() -> None:
    """Debounce repeated left-clicks: a click within 450 ms of the previous
    one is a double-click -> toggle the main window; a lone click shows the
    quick-view panel after a short delay (same contract as the official
    desktop app)."""
    global _last_activate, _click_job
    now = time.monotonic()
    if now - _last_activate < 0.45:
        _last_activate = 0.0
        if _click_job is not None:
            _click_job.cancel()
            _click_job = None
        _toggle_main_window()
        return
    _last_activate = now
    if _click_job is not None:
        # A single-click timer is already armed (not yet fired): ignore this
        # click so it cannot stack two panel toggles.
        return

    def _deliver_single() -> None:
        # Clear the slot FIRST so the next click can arm a fresh timer —
        # otherwise a second click after the panel opened would be silently
        # dropped (the stale Timer reference was still not None).
        global _click_job
        _click_job = None
        _show_quickpanel()

    _click_job = threading.Timer(0.35, _deliver_single)
    _click_job.daemon = True
    _click_job.start()


def _handle_quit() -> None:
    """Tray Quit: cancel any pending single-click then end the app."""
    global _click_job, _last_activate
    _last_activate = 0.0
    if _click_job is not None:
        _click_job.cancel()
        _click_job = None
    try:
        _hide_mini()
    except Exception:  # noqa: BLE001 - cosmetic
        pass
    _window_control("quit")


class _MiniAPI:
    """JS bridge for the quick-view panel buttons."""

    def __init__(self, base_url: str):
        self._base = base_url.rstrip("/")

    def open_main(self) -> None:
        _hide_mini()
        _window_control("show")

    def refresh(self) -> None:
        _api_post(f"{self._base}/api/refresh")


def _api_post(url: str, timeout: float = 60.0) -> bool:
    try:
        req = urllib.request.Request(url, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except OSError as exc:
        log.warning("api POST %s failed: %s", url, exc)
        return False


def _open_desktop_window(base_url: str) -> bool:
    """Open the frontend in a native desktop window (blocks until closed).

    Returns True when a window was shown and has since been closed.

    Strategy order — the plain browser is always the last resort:

      1. pywebview (if importable)   → Edge WebView2 native window (the
         verified-rendering path; pythonnet powers it, and the tray now
         controls the window through Win32 so it works regardless);
      2. desktop_window.open_window  → embedded WebView2 via ctypes
         (pure stdlib; kept as a fallback for machines without pythonnet);
      3. browser app-mode window     → msedge/chrome --app (no tabs);
      4. default browser             → last resort, keeps serving.
    """
    global _wv_window

    def _run_pywebview() -> bool:
        global _wv_window, _mini_window
        try:
            import webview  # pywebview -> Edge WebView2 native window
        except Exception as exc:  # noqa: BLE001 - fallback path
            log.warning("pywebview unavailable (%s)", exc)
            return False
        try:
            _wv_window = webview.create_window(
                _WINDOW_TITLE,
                base_url,
                width=WINDOW_WIDTH,
                height=WINDOW_HEIGHT,
                min_size=(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT),
                text_select=True,
            )
            # Quick-view panel (left-click on the tray): a small frameless
            # window, created hidden, shown/moved from the tray thread.
            _mini_window = webview.create_window(
                _MINI_TITLE,
                f"{base_url}/miniview.html",
                width=_MINI_WIDTH,
                height=_MINI_HEIGHT,
                frameless=True,
                hidden=True,
                js_api=_MiniAPI(base_url),
            )

            def _on_closing():
                """Close-to-tray for the pywebview path: honor the
                minimize_to_tray setting, else allow the close."""
                try:
                    from usage_monitor.settings import AppSettings

                    if bool(AppSettings().load().minimize_to_tray):
                        try:
                            _wv_window.hide()
                        except Exception:  # noqa: BLE001 - cosmetic
                            pass
                        return False
                except Exception:  # noqa: BLE001 - allow the close
                    pass
                return True

            _wv_window.events.closing += _on_closing
            webview.start(debug=False)
            _wv_window = None
            return True
        except Exception as exc:  # noqa: BLE001 - WebView2 missing, etc.
            log.error("pywebview desktop window failed (%s) — using "
                      "desktop_window fallback", exc, exc_info=True)
            _wv_window = None
            return False

    if _run_pywebview():
        return True

    # Fallback: embedded WebView2 via ctypes (pure stdlib).
    try:
        import desktop_window

        log.info("using embedded WebView2 (ctypes) for %s", base_url)
        try:
            rc = desktop_window.open_window(base_url, _WINDOW_TITLE)
        except Exception as exc:  # noqa: BLE001
            log.error("desktop_window failed (%s)", exc, exc_info=True)
            rc = 1
        if rc == 0:
            return True
    except Exception as exc:  # noqa: BLE001
        log.error("desktop_window unavailable (%s)", exc, exc_info=True)

    # Last resort: browser app-mode window, then the default browser.
    try:
        import desktop_window

        rc = desktop_window.open_window(
            base_url, _WINDOW_TITLE,
            mode=os.environ.get("AUM_DESKTOP_MODE") or "appmode",
        )
        return rc == 0
    except Exception as exc:  # noqa: BLE001
        log.error("app-mode window unavailable (%s)", exc, exc_info=True)
        return False


def _run_smoke(base_url: str) -> bool:
    """Startup self-test: probe health, the frontend page and the core API
    endpoints, then exit.  Never opens a window."""
    ok = True

    def probe(path: str, expect: str | None = None) -> bool:
        nonlocal ok
        try:
            with urllib.request.urlopen(f"{base_url}{path}", timeout=5) as resp:
                body = resp.read(2000).decode("utf-8", "replace")
                good = resp.status == 200 and (expect is None or expect in body)
                log.info("SMOKE %s %s -> %s",
                         "OK" if good else "FAIL", path, resp.status)
                ok = ok and good
                return good
        except (OSError, urllib.error.URLError) as exc:
            log.error("SMOKE FAIL %s -> %s", path, exc)
            ok = False
            return False

    probe("/health", '"ok"')
    probe("/", '<div id="root">')
    probe("/api/providers", '"providers"')
    probe("/api/accounts/credentials", '"accounts"')
    probe("/api/services", '"services"')
    return ok


def _parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="AIUsageMonitor",
        description="AI Usage Monitor desktop dashboard (web shell).",
    )
    ap.add_argument("--config", default=None,
                    help="path to JSON config file (or $AUM_CONFIG)")
    ap.add_argument("--settings-file", default=None,
                    help="settings.json path (default "
                         "%%LOCALAPPDATA%%\\AIUsageMonitor\\settings.json)")
    ap.add_argument("--refresh", type=float, metavar="SECONDS",
                    help="auto-refresh interval (default 300; min 15)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"first port to try (default {DEFAULT_PORT}, falls "
                         "forward)")
    ap.add_argument("--no-tray", action="store_true",
                    help="disable the system-tray icon (quit-on-close)")
    ap.add_argument("--no-auto-refresh", action="store_true",
                    help="disable periodic auto-refresh")
    ap.add_argument("--minimized", action="store_true",
                    help="start hidden in the tray (autostart)")
    ap.add_argument("--smoke-test", nargs="?", const=6.0, type=float,
                    metavar="SECONDS",
                    help="verify services then exit (no window)")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    _setup_logging()

    if _already_running():
        log.warning("another instance is already running — exiting")
        return 0

    # When frozen, run from the exe's directory so a config.json dropped
    # next to the executable is discovered (same contract as before).
    if getattr(sys, "frozen", False):
        try:
            os.chdir(Path(sys.executable).resolve().parent)
        except OSError:
            pass

    host = "127.0.0.1"
    port = _pick_port(host, args.port)
    if port is None:
        log.error("no free port in %d..%d — is another instance running?",
                  args.port, args.port + MAX_PORT_TRIES - 1)
        return 1

    log.info("starting AI Usage Monitor on http://%s:%d", host, port)
    app = create_app(
        config_path=args.config,
        settings_file=args.settings_file,
        auto_refresh=not args.no_auto_refresh,
    )
    if args.refresh is not None:
        app.state.service.settings.refresh_interval = max(15.0, args.refresh)
    server, thread = _serve(app, host, port)

    base_url = f"http://{host}:{port}"
    if not _wait_ready(server, thread, base_url):
        server.should_exit = True
        thread.join(timeout=10)
        return 1

    if args.smoke_test is not None:
        ok = _run_smoke(base_url)
        server.should_exit = True
        thread.join(timeout=10)
        log.info("GUI_SMOKE_%s", "OK" if ok else "FAIL")
        return 0 if ok else 1

    # ---- system tray (restored official behavior) ----------------------
    tray = None
    if not args.no_tray:
        try:
            from desktop_tray import DesktopTray

            def on_tray(cmd: str) -> None:
                log.info("tray command: %s", cmd)
                try:
                    if cmd == "activate":
                        # left single/double click on the tray icon
                        _handle_activate()
                    elif cmd == "toggle":
                        _toggle_main_window()
                    elif cmd == "refresh":
                        if _api_post(f"{base_url}/api/refresh"):
                            if tray is not None:
                                tray.update_now()
                    elif cmd == "settings":
                        # The in-app settings page holds the full account &
                        # credential management (add-account form with API
                        # key, credential badges, set/clear buttons), so the
                        # tray only needs this one navigation target — the
                        # old standalone setup page was removed.
                        _window_control("show")
                        _navigate_or_fallback(cmd, f"{base_url}/#/settings")
                    elif cmd == "quit":
                        _handle_quit()
                except Exception as exc:  # noqa: BLE001 - tray must survive
                    log.exception("tray command %r failed", cmd)

            tray = DesktopTray(base_url, on_tray)
            if not tray.start():
                tray = None
        except Exception as exc:  # noqa: BLE001 - tray is optional
            log.warning("tray unavailable: %s", exc)
            tray = None

    try:
        import desktop_window

        desktop_window.set_minimize_to_tray_allowed(tray is not None)
        desktop_window.set_start_minimized(bool(args.minimized))
    except Exception:  # noqa: BLE001 - only matters for the ctypes path
        pass

    log.info("server ready — opening desktop window at %s", base_url)
    used_window = _open_desktop_window(base_url)
    if not used_window:
        log.info("opening default browser at %s", base_url)
        try:
            webbrowser.open(base_url)
        except Exception:  # noqa: BLE001 - never let browser launch break
            log.warning("could not open the default browser", exc_info=True)
        # Browser fallback mode: keep serving until the process is stopped.
        try:
            while not server.should_exit and thread.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            log.info("stopping…")

    log.info("AI Usage Monitor stopped")
    if tray is not None:
        tray.stop()
    server.should_exit = True
    thread.join(timeout=10)
    return 0


if __name__ == "__main__":
    sys.exit(main())