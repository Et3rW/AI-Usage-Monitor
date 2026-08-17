"""Small native-Windows visual helpers (best-effort, never crash).

- ``round_corners(win)`` — asks DWM for rounded window corners (Windows 11
  only; silently ignored on older systems) so Tk windows get the modern
  rounded look without any borderless tricks.
- ``fade_in(win)`` — quick opacity fade for popup windows (quick panel).
- ``pick_font_family(root, candidates)`` — first font family actually
  installed on the system (e.g. "Segoe UI Variable" on Windows 11), with a
  guaranteed fallback, so the UI uses the most modern typeface available.

Everything is wrapped so any failure degrades to the plain rectangular
window / default font — these helpers must never break the app.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

# DWMWINDOWATTRIBUTE::DWMWA_WINDOW_CORNER_PREFERENCE (Windows 11 22000+)
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_ROUND = 2

FONT_CANDIDATES = ("Segoe UI Variable", "Segoe UI", "Tahoma")


def round_corners(win, prefer: int = _DWMWCP_ROUND) -> None:
    """Best-effort rounded corners for a Tk window (DWM, Windows 11+)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = win.winfo_id()
        pref = ctypes.c_int(prefer)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, _DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception as e:  # noqa: BLE001 - cosmetic
        log.debug("rounded corners unavailable: %s", e)


# DWMWA_USE_IMMERSIVE_DARK_MODE: 20 on Windows 10 1903+/11, 19 on older
_DWMWA_USE_IMMERSIVE_DARK_MODE = (20, 19)


def dark_title_bar(win, dark: bool = True) -> None:
    """Best-effort dark title bar (DWM immersive dark mode, Windows 10+)
    so top-level windows blend into the Aurora Night theme."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = win.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        for attr in _DWMWA_USE_IMMERSIVE_DARK_MODE:
            try:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
                break
            except Exception:  # noqa: BLE001 - try the next attribute id
                continue
    except Exception as e:  # noqa: BLE001 - cosmetic
        log.debug("dark title bar unavailable: %s", e)


def fade_in(win, steps: int = 10, delay_ms: int = 10) -> None:
    """Quick opacity fade-in for a popup (best-effort)."""
    try:
        win.attributes("-alpha", 0.0)

        def _step(i: int = 0) -> None:
            try:
                if not win.winfo_exists():
                    return
                win.attributes("-alpha",
                               min(1.0, (i + 1) / steps))
                if i + 1 < steps:
                    win.after(delay_ms, lambda: _step(i + 1))
            except Exception:  # noqa: BLE001 - cosmetic
                pass

        _step()
    except Exception as e:  # noqa: BLE001 - cosmetic
        log.debug("fade-in unavailable: %s", e)


def pick_font_family(root, candidates: tuple[str, ...] = FONT_CANDIDATES
                     ) -> str:
    """First candidate actually installed, else the last one (fallback)."""
    try:
        from tkinter import font as tkfont

        installed = set(tkfont.families(root))
        for family in candidates:
            if family in installed:
                return family
    except Exception as e:  # noqa: BLE001 - fall back to default
        log.debug("font detection unavailable: %s", e)
    return candidates[-1]
