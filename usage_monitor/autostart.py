"""Windows autostart (HKCU Run key) — no admin rights needed.

The command starts the app minimized to the tray: the frozen EXE with
``--minimized``, or pythonw + gui_entry.py in development.
"""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AIUsageMonitor"


def _command() -> str | None:
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}" --minimized'
    # The default UI is the web desktop shell (launcher.py); the legacy Tk
    # entry point (gui_entry.py) still exists for --no-web mode.
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))), "launcher.py")
    if not os.path.isfile(script):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
            __file__))), "gui_entry.py")
    pythonw = _pythonw()
    if not pythonw or not os.path.isfile(script):
        return None
    return f'"{pythonw}" "{script}" --minimized'


def _pythonw() -> str | None:
    exe = sys.executable
    candidate = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.isfile(candidate):
        return candidate
    return None


def is_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except OSError:
        return False


def enable() -> bool:
    command = _command()
    if not command:
        log.warning("autostart: cannot build command (frozen=%s)",
                    getattr(sys, "frozen", False))
        return False
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
        log.info("autostart enabled: %s", command)
        return True
    except OSError as e:  # pragma: no cover - registry access
        log.warning("autostart enable failed: %s", e)
        return False


def disable() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return True
    except OSError as e:  # pragma: no cover - registry access
        log.warning("autostart disable failed: %s", e)
        return False


def sync(enable_flag: bool) -> bool:
    """Make the registry match the desired state; returns True on success."""
    if enable_flag:
        return enable()
    return disable()
