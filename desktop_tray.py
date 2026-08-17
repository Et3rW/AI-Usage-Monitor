"""System-tray integration for the web desktop shell.

Restores the official desktop app's tray behavior (lost in the web remake):

- mouse hover over the tray icon -> tooltip with a one-line summary,
- left single/double click -> toggle the main window (hidden/shown),
- right-click -> live status menu (one entry per service) plus
  Open / Refresh / Settings / Help / Accounts & credentials / Quit,
- balloon notifications for quota alerts (``notify``).

All callbacks run on pystray/poller threads and only post commands to the
launcher via a thread-safe callback — they never touch the UI thread
directly.  Data comes from the local REST API (same engine as the pages),
so the menu always shows live numbers.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from typing import Callable

log = logging.getLogger(__name__)

CommandFn = Callable[[str], None]

_MENU_REFRESH_SECONDS = 20.0


def _api_get(url: str, timeout: float = 8.0):
    """GET a local API URL; returns the decoded envelope data or None."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("ok"):
                return body.get("data")
    except OSError as exc:
        log.debug("tray api GET %s failed: %s", url, exc)
    except ValueError as exc:
        log.debug("tray api GET %s bad json: %s", url, exc)
    return None


def _summary_items(services_data: dict | None) -> list[str]:
    """One display line per service, mirroring the desktop tray menu."""
    if not services_data:
        return []
    out: list[str] = []
    for svc in services_data.get("services", []):
        status = svc.get("status", "unavailable")
        name = svc.get("account") or svc.get("provider") or "?"
        if status == "disabled":
            out.append(f"{name}: {_LBL_OFFLINE}")
            continue
        if status == "error":
            out.append(f"{name}: {_LBL_ERROR}")
            continue
        recs = svc.get("records") or []
        primary = _primary_of(recs)
        out.append(f"{name}: {primary}" if primary else f"{name}: -")
    return out


def _primary_of(records: list[dict]) -> str | None:
    """First meaningful remaining/balance/percentage summary string."""
    for r in records:
        pct = r.get("percentage")
        if pct is not None:
            try:
                return f"{100.0 - float(pct):.0f}%"
            except (TypeError, ValueError):
                continue
        remaining = r.get("remaining")
        meta = r.get("meta") or {}
        if remaining is not None and meta.get("currency"):
            return f"{remaining} {meta['currency']}"
        if remaining is not None:
            return str(remaining)
    return None


_LBL_OFFLINE = "offline"
_LBL_ERROR = "error"
_LBL_ACTIVATE = "打开 / 隐藏窗口 (Open / Hide)"
_LBL_SHOW = "显示窗口 (Show)"
_LBL_REFRESH = "刷新 (Refresh now)"
_LBL_SETTINGS = "设置 (Settings)"
_LBL_SETUP = "账户与凭据 (Accounts & credentials)"
_LBL_QUIT = "退出 (Quit)"


class DesktopTray:
    """Owns the pystray icon; safe to call from any thread."""

    def __init__(self, base_url: str, on_command: CommandFn, image=None):
        self._base = base_url.rstrip("/")
        self._on_command = on_command
        self._image = image
        self._icon = None
        self._started = False
        self._stop = threading.Event()
        self._poller: threading.Thread | None = None

    # -- lifecycle -------------------------------------------------------
    def start(self) -> bool:
        if self._started:
            return True
        try:
            import pystray

            from usage_monitor.gui.icon import make_icon_image

            image = self._image or make_icon_image(64)
            menu = pystray.Menu(
                # The default menu item is what a LEFT single-click on the
                # tray icon triggers (official desktop behavior); the app
                # layer debounces it to tell single-click (quick view) from
                # double-click (toggle the main window).
                pystray.MenuItem(_LBL_ACTIVATE,
                                 lambda icon, item: self._on_command("activate"),
                                 default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(_LBL_SHOW,
                                 lambda icon, item: self._on_command("show")),
                pystray.MenuItem(_LBL_REFRESH,
                                 lambda icon, item: self._on_command("refresh")),
                pystray.MenuItem(_LBL_SETTINGS,
                                 lambda icon, item: self._on_command("settings")),
                pystray.MenuItem(_LBL_SETUP,
                                 lambda icon, item: self._on_command("setup")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(_LBL_QUIT,
                                 lambda icon, item: self._on_command("quit")),
            )
            self._icon = pystray.Icon("aum-desktop", image, "AI Usage Monitor",
                                      menu)
            # click = toggle the window (a single-click on Windows fires the
            # default menu item, which we set to the toggle action).
            self._icon.default = menu  # keep reference alive
            self._started = True
            self._icon.run_detached()
        except Exception as exc:  # noqa: BLE001 - tray is optional
            log.warning("tray icon unavailable: %s", exc)
            self._icon = None
            self._started = False
            return False

        self._stop.clear()
        self._poller = threading.Thread(target=self._poll_loop,
                                        name="aum-tray-poll",
                                        daemon=True)
        self._poller.start()
        log.info("tray icon started")
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001 - best effort
                pass
        self._icon = None
        self._started = False

    @property
    def active(self) -> bool:
        return self._started and self._icon is not None

    # -- data / menu -----------------------------------------------------
    def _poll_loop(self) -> None:
        """Refresh menu + tooltip from the API on an interval."""
        while not self._stop.is_set():
            try:
                self.update_now()
            except Exception:  # noqa: BLE001 - poller must never die
                log.exception("tray poll failed")
            self._stop.wait(_MENU_REFRESH_SECONDS)

    def update_now(self) -> None:
        """Rebuild the right-click menu + tooltip from the latest snapshot."""
        if not self.active:
            return
        import pystray

        services = _api_get(f"{self._base}/api/services")
        lines = _summary_items(services)
        items = [
            # Keep the default item (left-click target) alive across menu
            # rebuilds so single-click/double-click keep working.
            pystray.MenuItem(_LBL_ACTIVATE,
                             lambda icon, item: self._on_command("activate"),
                             default=True),
        ]
        if lines:
            items.append(pystray.Menu.SEPARATOR)
            for line in lines:
                items.append(pystray.MenuItem(line[:60], None, enabled=False))
        items += [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(_LBL_SHOW,
                             lambda icon, item: self._on_command("show")),
            pystray.MenuItem(_LBL_REFRESH,
                             lambda icon, item: self._on_command("refresh")),
            pystray.MenuItem(_LBL_SETTINGS,
                             lambda icon, item: self._on_command("settings")),
            pystray.MenuItem(_LBL_SETUP,
                             lambda icon, item: self._on_command("setup")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(_LBL_QUIT,
                             lambda icon, item: self._on_command("quit")),
        ]
        try:
            self._icon.menu = pystray.Menu(*items)
            self._icon.title = _tooltip(lines)
            self._icon.update_menu()
        except Exception as exc:  # noqa: BLE001 - cosmetic
            log.debug("tray menu update failed: %s", exc)

    def notify(self, title: str, message: str) -> None:
        """Show a balloon notification from the tray icon (best effort)."""
        if not self.active:
            return
        try:
            self._icon.notify(str(message)[:255], str(title)[:63])
        except Exception as exc:  # noqa: BLE001 - notifications are best-effort
            log.warning("tray notify failed: %s", exc)


def _tooltip(lines: list[str]) -> str:
    if not lines:
        return "AI Usage Monitor"
    return "AI Usage Monitor — " + " | ".join(lines)[:90]