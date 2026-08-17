"""Tray-icon hover detection (Windows, ctypes only).

The tray preview panel is shown while the mouse hovers the tray icon and
hidden when the mouse leaves both the icon and the panel.  pystray does not
expose hover events, so we poll cheap Win32 state from the Tk UI thread:

- ``GetCursorPos``            -> cursor position
- ``Shell_NotifyIconGetRect`` -> the tray icon's on-screen rectangle (needs
  the same hwnd/uID the icon was registered with — pystray uses
  ``id(icon)`` as the uID, see pystray._win32.Icon._message)

Everything here is plain ctypes + pure logic so it can be unit-tested
without a display or a real tray icon: the watcher takes injectable
probe callbacks and never touches Tk itself.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Callable

log = logging.getLogger(__name__)

Rect = tuple[int, int, int, int]   # (left, top, right, bottom)
Pos = tuple[int, int]


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def cursor_pos() -> Pos | None:
    """Current cursor position in screen pixels, or None on failure."""
    try:
        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:  # noqa: BLE001 - probe is best-effort
        pass
    return None


def icon_rect(icon) -> Rect | None:
    """Screen rectangle of a pystray icon, or None when unavailable.

    ``icon`` is the pystray.Icon instance; its ``_hwnd`` plus ``id(icon)``
    are exactly the hwnd/uID the icon was registered with, so
    ``Shell_NotifyIconGetRect`` (Windows 7+) returns the on-screen bounds.
    A zero-area rectangle means the icon is currently hidden (overflow
    area) and is reported as None.
    """
    hwnd = getattr(icon, "_hwnd", None)
    if not hwnd:
        return None
    try:
        shell32 = ctypes.windll.shell32
        fn = shell32.Shell_NotifyIconGetRect
    except (AttributeError, OSError):  # pragma: no cover - old Windows
        return None
    try:
        fn.argtypes = [wintypes.HWND, ctypes.c_uint, ctypes.POINTER(_RECT)]
        fn.restype = ctypes.c_long  # HRESULT
        rect = _RECT()
        hr = fn(hwnd, ctypes.c_uint(id(icon)), ctypes.byref(rect))
    except Exception:  # noqa: BLE001 - probe is best-effort
        return None
    if hr != 0:  # not S_OK
        return None
    if rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def rect_contains(rect: Rect, pos: Pos) -> bool:
    """True when ``pos`` lies inside ``rect`` (inclusive edges)."""
    left, top, right, bottom = rect
    x, y = pos
    return left <= x <= right and top <= y <= bottom


class HoverWatcher:
    """Decides when to show/hide the tray preview panel from cursor polls.

    All inputs are injected so tests can drive it with fake rects:
    - ``icon_rect_fn``: () -> Rect | None
    - ``cursor_pos_fn``: () -> Pos | None
    - ``panel_visible_fn``: () -> bool
    - ``panel_rect_fn``: () -> Rect | None   (screen rect of the panel)
    - ``show_fn`` / ``hide_fn``: callbacks with no arguments
    """

    def __init__(self, icon_rect_fn: Callable[[], Rect | None],
                 cursor_pos_fn: Callable[[], Pos | None],
                 panel_visible_fn: Callable[[], bool],
                 panel_rect_fn: Callable[[], Rect | None],
                 show_fn: Callable[[], None],
                 hide_fn: Callable[[], None]):
        self._icon_rect = icon_rect_fn
        self._cursor_pos = cursor_pos_fn
        self._panel_visible = panel_visible_fn
        self._panel_rect = panel_rect_fn
        self._show = show_fn
        self._hide = hide_fn

    def poll(self) -> str | None:
        """One hover decision.  Returns "show", "hide" or None."""
        pos = self._cursor_pos()
        if pos is None:
            return None
        icon = self._icon_rect()
        if icon is None:
            # tray icon not detectable (hidden/overflow): leave the panel
            # alone — the auto-close timer still applies for click mode
            return None
        inside_icon = rect_contains(icon, pos)
        visible = self._panel_visible()
        if inside_icon and not visible:
            self._show()
            return "show"
        if visible:
            panel = self._panel_rect()
            if panel is not None and rect_contains(panel, pos):
                return None  # cursor is on the panel: keep it open
            if not inside_icon:
                self._hide()
                return "hide"
        return None
