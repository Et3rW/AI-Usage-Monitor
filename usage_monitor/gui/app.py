"""Tkinter main window for the AI Usage Monitor.

Product contract (enforced by tests):
- the view only talks to ``UsageController`` and renders plain JSON-safe
  snapshots; it never imports providers, the HTTP layer, credentials or the
  Monitor;
- the main window answers the four user questions at a glance: what is
  connected (account cards), how much is left (headline metrics + per-window
  remaining percentages and progress bars), what is running low (status
  colors + alerts), when it resets (reset times on each card);
- the dashboard only shows connected services: providers without a
  configured account (e.g. Moonshot / OpenRouter before setup) are hidden,
  and the user can additionally hide/show any card from Settings →
  Accounts (hidden cards stay monitored and alerted);
- the whole display zooms with the window: cards AND their inner content
  (fonts, paddings, quota bars, reset times) scale proportionally to the
  window size (uniform columns, weighted rows, bars stretch), so the
  content grows with the window; inside each card the lines stay compact
  and top-aligned — extra height is never stretched into sparse gaps;
- technical detail lives in the per-account detail dialog, not on the home
  page;
- closing the window minimizes to the tray by default (app keeps running);
- tray: hover → quick glance panel, single-click → quick panel fallback,
  double-click → toggle main window, right-click → live status menu +
  settings;
- quota alerts fire as Windows notifications (anti-pester dedup in
  usage_monitor.alerts).

Refresh runs on a background thread; the UI never blocks on network I/O.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import queue
import sys
import time
import tkinter as tk
from tkinter import ttk

from ..alerts import AlertEngine
from . import format as fmt
from .bars import QuotaBar as _QuotaBar
from .controller import UsageController
from .fx import dark_title_bar as _dark_title_bar
from .fx import pick_font_family as _pick_font
from .fx import round_corners as _round_corners
from .help_window import HelpWindow
from .hover import HoverWatcher
from .i18n import Translator
from .quickpanel import QuickPanel
from .settings_window import SettingsWindow
from . import theme as th
from .theme import (FONT_BIG_NUMBER, FONT_BODY, FONT_CARD, FONT_SMALL,
                    FONT_TITLE, apply_ttk_style)
from .tray import TrayManager

log = logging.getLogger(__name__)

TITLE = "AI Usage Monitor"

_STATUS_LABEL_KEY = {
    "ok": "status.ok",
    "warning": "status.warning",
    "error": "status.error",
    "unavailable": "status.unavailable",
    "disabled": "status.disabled",
}


def _log_dir() -> str | None:
    """First writable candidate: $AUM_LOG_DIR, LOCALAPPDATA, TEMP, exe dir."""
    candidates = []
    override = os.environ.get("AUM_LOG_DIR")
    if override:
        candidates.append(override)
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(os.path.join(os.environ["LOCALAPPDATA"],
                                       "AIUsageMonitor"))
    if os.environ.get("TEMP"):
        candidates.append(os.path.join(os.environ["TEMP"], "AIUsageMonitor"))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable),
                                       "AIUsageMonitor"))
    candidates.append(os.path.join(os.getcwd(), "AIUsageMonitor"))
    for candidate in candidates:
        try:
            os.makedirs(candidate, exist_ok=True)
            return candidate
        except OSError:
            continue
    return None


def _setup_logging() -> None:
    log_dir = _log_dir()
    try:
        from logging.handlers import RotatingFileHandler

        handler = RotatingFileHandler(
            os.path.join(log_dir, "aum.log"), maxBytes=1_000_000,
            backupCount=2, encoding="utf-8",
        )
        logging.basicConfig(
            level=logging.INFO, handlers=[handler],
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    except (OSError, ValueError, TypeError):  # pragma: no cover - fallback
        logging.basicConfig(level=logging.INFO)


def _already_running() -> bool:
    """Single-instance guard via a named mutex (best-effort).

    The mutex name can be overridden with ``AUM_INSTANCE_MUTEX`` (used by
    tests / CI smoke runs so parallel instances never collide)."""
    name = os.environ.get("AUM_INSTANCE_MUTEX") or "Local\\AIUsageMonitor"
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, name)
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return True
        globals()["_MUTEX_HANDLE"] = handle  # keep alive for process lifetime
        return False
    except Exception:  # noqa: BLE001 - guard is best-effort
        return False


def _show_message(title: str, text: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    except Exception:  # noqa: BLE001 - cosmetic
        pass


def _enable_dpi_awareness() -> None:
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001 - cosmetic
        pass


class DashboardApp:
    def __init__(self, root: tk.Tk, controller: UsageController, *,
                 tray: bool = True, auto_refresh: bool = True,
                 smoke_test: bool = False, smoke_seconds: float = 4.0,
                 minimized: bool = False):
        self.root = root
        self.controller = controller
        self.tray_enabled = tray
        self.auto_refresh = auto_refresh
        self.smoke_test = smoke_test
        self.smoke_seconds = smoke_seconds
        self.start_minimized = minimized
        self._closing = False
        self._rendered_once = False
        self._ui_queue: "queue.Queue[str]" = queue.Queue()
        self._countdown: float = float("inf")
        self._last_activate = 0.0
        self._activate_job: str | None = None

        self.tr = Translator(controller.settings.language)
        # UI theme follows the setting (dark / light / system); the palette
        # is activated BEFORE any color is configured on the root or its
        # widgets (set_theme is idempotent, _apply_theme re-activates it).
        self._theme_mode = controller.settings.theme
        th.set_theme(th.resolve_theme(self._theme_mode))
        # modern typeface when available (Segoe UI Variable on Windows 11)
        self._font_family = _pick_font(self.root)
        _round_corners(self.root)
        self.tray = TrayManager(self.tr, self._post)
        self.quick_panel = QuickPanel(root, self.tr, self._post)
        self.settings_window: SettingsWindow | None = None
        self.help_window: HelpWindow | None = None
        self.alert_engine = AlertEngine(notify=self._notify_alert)
        # tray-hover preview: shows the quick panel while the mouse hovers
        # the tray icon, hides it when the mouse leaves icon + panel
        self._hover = HoverWatcher(
            icon_rect_fn=self.tray.icon_rect,
            cursor_pos_fn=self._cursor_pos,
            panel_visible_fn=self.quick_panel.visible,
            panel_rect_fn=self.quick_panel.rect,
            show_fn=self._show_hover_panel,
            hide_fn=self.quick_panel.hide,
        )

        self._cards: dict[str, dict] = {}
        # proportional zoom state: the whole UI rebuilds at a uniform scale
        # derived from the window size (see _on_root_resize)
        self._ui_scale = 1.0
        self._resize_job: str | None = None
        self._window_mapped = False
        self._last_update_label: tk.Label | None = None
        self._next_refresh_label: tk.Label | None = None
        self._refreshing_label: tk.Label | None = None
        self._errors_btn: ttk.Button | None = None
        self._error_text: tk.Text | None = None
        self._errors_shown = False
        self._snapshot: dict = {}

        root.title(TITLE)
        root.configure(bg=th.C_BG)
        self._center_window(root, 760, 600)
        root.minsize(680, 520)
        root.bind("<Map>", self._on_root_map)
        root.bind("<Configure>", self._on_root_resize)
        self._apply_theme()
        self._build_ui()
        self._set_window_icon()
        tray_ok = False
        if tray:
            tray_ok = self.tray.start()
        if minimized and tray_ok:
            root.withdraw()
        elif minimized and not tray_ok:
            # no tray available: never start hidden, the user could not find
            # the app again
            root.deiconify()
        self._poll()
        self._poll_hover()
        self._poll_system_theme()
        if self.auto_refresh:
            self._countdown = self._interval()
            self._tick()
        self.controller.start_refresh()
        if self.smoke_test:
            root.after(int(self.smoke_seconds * 1000), self._smoke_exit)

    # -- construction ------------------------------------------------------
    @staticmethod
    def _center_window(win: tk.Tk, width: int, height: int) -> None:
        """Place the main window centered on the primary screen (the
        previous fixed top-left placement felt lost on large displays)."""
        try:
            x = max(0, (win.winfo_screenwidth() - width) // 2)
            y = max(0, (win.winfo_screenheight() - height) // 2)
            win.geometry(f"{width}x{height}+{x}+{y}")
        except Exception:  # noqa: BLE001 - cosmetic
            win.geometry(f"{width}x{height}")

    def _interval(self) -> float:
        return max(15.0, float(self.controller.refresh_interval))

    # -- proportional zoom --------------------------------------------------
    # Design size the UI is laid out for; the actual window size relative to
    # it gives the uniform zoom factor applied to every font / padding / bar.
    BASE_WIDTH = 760
    BASE_HEIGHT = 600
    MIN_UI_SCALE = 0.75
    MAX_UI_SCALE = 4.0

    def _s(self, value):
        """Scale a base-design size (int/float, or a tuple of them) by the
        current UI scale.  Zero stays zero so it keeps its meaning — e.g. a
        ``pady=(4, 0)`` tuple scales to ``(8, 0)``, not ``(8, 1)``."""
        if isinstance(value, tuple):
            return tuple(self._s(v) for v in value)
        if value == 0:
            return 0
        return max(1, int(round(value * self._ui_scale)))

    def _font(self, font: tuple) -> tuple:
        """Scale a theme font tuple (family, size, *style) by the current
        UI scale so every widget font follows the window size.  Segoe UI is
        upgraded to the most modern installed family (Segoe UI Variable on
        Windows 11); monospace stays untouched."""
        family, size = font[0], font[1]
        if family == "Segoe UI":
            family = self._font_family
        return (family, max(6, int(round(size * self._ui_scale))),
                *font[2:])

    def _flat_button(self, parent, text: str, command, *, bg=None, fg=None,
                     active_bg=None, padx: int = 12,
                     pady: int = 5) -> tk.Button:
        """Modern flat button: soft fill, subtle hover tint, no bevel.

        Replaces the native (vista) ttk buttons on the main window so the
        header / card actions match the rest of the redesign.  All sizes
        scale with the window like every other widget.  The fill colors
        default to the *current* theme (resolved at call time)."""
        bg = bg or th.C_BTN_SOFT
        fg = fg or th.C_TEXT
        active_bg = active_bg or th.C_BTN_SOFT_ACTIVE
        btn = tk.Button(
            parent, text=text, command=command, font=self._font(FONT_BODY),
            bg=bg, fg=fg, activebackground=active_bg, activeforeground=fg,
            disabledforeground=th.C_DIM, relief="flat", bd=0,
            highlightthickness=0, cursor="hand2",
            padx=self._s(padx), pady=self._s(pady),
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=active_bg))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
        return btn

    def _build_gauge(self, parent, size: int) -> tk.Canvas:
        """Small 180° gauge used as the logo mark in the header (needle at
        30%, echoing the app icon): violet arc, teal needle."""
        c = tk.Canvas(parent, width=size, height=size, bg=th.C_BG,
                      highlightthickness=0, bd=0)
        m = 2
        r = size / 2 - m - 1
        c.create_arc(m, m, size - m, size - m, start=180, extent=180,
                     style="arc", outline=th.C_ACCENT2,
                     width=max(2, size // 9))
        ang = math.radians(180 + 180 * 0.3)
        x = size / 2 + (r - 1) * math.cos(ang)
        y = size / 2 + (r - 1) * math.sin(ang)
        c.create_line(size / 2, size / 2, x, y, fill=th.C_ACCENT,
                      width=max(2, size // 9), capstyle="round")
        c.create_oval(size / 2 - 1.5, size / 2 - 1.5, size / 2 + 1.5,
                      size / 2 + 1.5, fill=th.C_ACCENT, outline="")
        return c

    def _on_root_map(self, event) -> None:
        if event.widget is self.root:
            self._window_mapped = True

    def _on_root_resize(self, event) -> None:
        """Zoom-to-fit: once the window is mapped, every size change
        recomputes a uniform scale (min of the width/height ratios vs the
        760x600 design size — content never clips, never overflows) and
        rebuilds the UI at that scale, so cards and their content grow
        proportionally with the window and leave no blank space."""
        if event.widget is not self.root or not self._window_mapped:
            return
        if self._closing:
            return
        scale = min(event.width / self.BASE_WIDTH,
                    event.height / self.BASE_HEIGHT)
        scale = max(self.MIN_UI_SCALE, min(self.MAX_UI_SCALE, scale))
        if abs(scale - self._ui_scale) < 0.02:
            return
        if self._resize_job is not None:
            try:
                self.root.after_cancel(self._resize_job)
            except Exception:  # pragma: no cover - already fired
                pass
        # debounce: rebuild once the user pauses the resize
        self._resize_job = self.root.after(
            150, lambda: self._apply_scale(scale))

    def _apply_scale(self, scale: float) -> None:
        self._resize_job = None
        self._ui_scale = scale
        try:
            self._apply_theme()
            self.rebuild_ui()
        except Exception:  # noqa: BLE001 - a resize must never kill the app
            log.exception("scale rebuild failed")

    def _apply_theme(self) -> None:
        """Activate the UI theme from the current setting and restyle every
        ttk surface to match.

        The palette is resolved from Settings → General ("dark" | "light" |
        "system"); "system" follows the Windows light/dark preference.  The
        ttk theme is switched to "clam": unlike "vista" it honors every
        style option (Treeview background, notebook tabs, button fills…), so
        all ttk surfaces can be drawn in the theme colors instead of native
        white.  The native title bar is darkened/lightened to match."""
        try:
            th.set_theme(th.resolve_theme(self.controller.settings.theme))
            _dark_title_bar(self.root, dark=th.current.dark)
            self.root.configure(bg=th.C_BG)
            style = ttk.Style(self.root)
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure("TFrame", background=th.C_BG)
            style.configure("TLabel", background=th.C_BG, foreground=th.C_TEXT)
            style.configure("TLabelframe", background=th.C_BG)
            style.configure("TLabelframe.Label", background=th.C_BG,
                            foreground=th.C_TEXT)
            style.configure("TNotebook", background=th.C_BG)
            style.configure("TNotebook.Tab", background=th.C_BG,
                            foreground=th.C_TEXT)
            # ttk widgets take their font from the style: scale it too so
            # buttons / dropdowns grow with the window
            style.configure("TButton", font=self._font(FONT_BODY))
            style.configure("TCombobox", font=self._font(FONT_BODY))
            apply_ttk_style(style, self._font(FONT_BODY))
        except Exception:  # noqa: BLE001 - theme is cosmetic
            pass

    def _poll_system_theme(self) -> None:
        """Live "follow system" mode: when the Windows light/dark preference
        flips, the whole app (main window, settings, help, tray preview)
        switches theme without a restart.  Polled every 5 s — a registry
        read is cheap and the theme only re-applies on an actual change."""
        if self._closing:
            return
        try:
            if self.controller.settings.theme == "system":
                before = th.current.name
                self._apply_theme()
                if th.current.name != before:
                    self._on_theme_switched()
        except Exception:  # noqa: BLE001 - polling must never kill the app
            log.exception("system theme poll failed")
        self.root.after(5000, self._poll_system_theme)

    def _on_theme_switched(self) -> None:
        """Rebuild every surface after the active theme changed (settings
        switch or Windows flip): main window, settings window, help window
        and the tray preview panel (rebuilt on its next show)."""
        try:
            self.quick_panel.destroy()
        except Exception:  # noqa: BLE001 - cosmetic
            pass
        if (self.settings_window is not None
                and self.settings_window._window is not None  # noqa: SLF001
                and self.settings_window._window.winfo_exists()):
            try:
                self.settings_window._rebuild()  # noqa: SLF001
            except Exception:  # noqa: BLE001 - cosmetic
                log.exception("settings window theme rebuild failed")
        if self.help_window is not None:
            try:
                self.help_window.close()
            except Exception:  # noqa: BLE001 - cosmetic
                pass
            self.help_window = None
        self.rebuild_ui()

    def _set_window_icon(self) -> None:
        try:
            from .icon import make_photoimage

            photo = make_photoimage(self.root)
            if photo is not None:
                self.root.iconphoto(True, photo)
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    def _build_ui(self) -> None:
        tr = self.tr
        for child in self.root.winfo_children():
            if isinstance(child, tk.Toplevel):
                # Settings / help / quick-panel / detail windows are separate
                # Toplevels owned by the app; destroying them here would make
                # the settings window vanish on every settings change (the
                # "alerts page crashes" bug).
                continue
            child.destroy()
        self._cards = {}
        pad = {"padx": self._s(10), "pady": self._s(4)}
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(3, weight=1)

        # header (brand + actions)
        header = tk.Frame(self.root, bg=th.C_BG)
        header.grid(row=0, column=0, sticky="ew", **pad)
        header.columnconfigure(0, weight=1)
        title_box = tk.Frame(header, bg=th.C_BG)
        title_box.grid(row=0, column=0, sticky="w")
        # gauge logo mark + title + tagline
        self._header_gauge = self._build_gauge(title_box, self._s(26))
        self._header_gauge.pack(side="left", padx=(0, self._s(8)))
        tk.Label(title_box, text=tr.t("app.title"), bg=th.C_BG, fg=th.C_TEXT,
                 font=self._font(FONT_TITLE)).pack(side="left")
        tk.Label(title_box, text="  " + tr.t("app.tagline"), bg=th.C_BG,
                 fg=th.C_DIM, font=self._font(FONT_SMALL)).pack(
            side="left", pady=(self._s(4), 0))
        self._refreshing_label = tk.Label(header, text="", bg=th.C_BG,
                                          fg=th.C_ACCENT,
                                          font=self._font(FONT_SMALL))
        self._refreshing_label.grid(row=0, column=1, sticky="e",
                                    padx=(self._s(8), 0))
        self._refresh_btn = self._flat_button(header, tr.t("main.refresh_btn"),
                                              self._on_refresh_click)
        self._refresh_btn.grid(row=0, column=2, sticky="e",
                               padx=(self._s(8), 0))
        self._settings_btn = self._flat_button(header,
                                               tr.t("main.settings_btn"),
                                               self._open_settings)
        self._settings_btn.grid(row=0, column=3, sticky="e",
                                padx=(self._s(8), 0))
        self._help_btn = self._flat_button(header, tr.t("main.help_btn"),
                                           self._open_help)
        self._help_btn.grid(row=0, column=4, sticky="e",
                            padx=(self._s(8), 0))

        # hairline under the header: aurora segments (teal → violet)
        sep = tk.Frame(self.root, bg=th.C_BG)
        sep.grid(row=1, column=0, sticky="ew", padx=self._s(10))
        tk.Frame(sep, bg=th.C_ACCENT, width=self._s(26), height=2).pack(
            side="left")
        tk.Frame(sep, bg=th.C_ACCENT2, width=self._s(26), height=2).pack(
            side="left", padx=(self._s(5), 0))
        tk.Frame(sep, bg=th.C_BORDER, height=2).pack(side="left", fill="x",
                                                  expand=True)

        # hero status strip: overall health at a glance
        self._build_hero()

        # overview cards (raised dark cards on the night-navy page); the
        # area grows with the window so the cards fill it and leave no
        # blank space
        overview = tk.Frame(self.root, bg=th.C_BG)
        overview.grid(row=3, column=0, sticky="nsew", padx=self._s(10),
                      pady=(self._s(6), self._s(6)))
        overview.columnconfigure(0, weight=1)
        overview.rowconfigure(1, weight=1)
        # section title with a small aurora bar (modern detail)
        section = tk.Frame(overview, bg=th.C_BG)
        section.grid(row=0, column=0, sticky="w", pady=(self._s(2),
                                                        self._s(6)))
        tk.Frame(section, bg=th.C_ACCENT, width=self._s(3),
                 height=self._s(13)).pack(side="left",
                                          padx=(0, self._s(4)))
        tk.Frame(section, bg=th.C_ACCENT2, width=self._s(3),
                 height=self._s(13)).pack(side="left",
                                          padx=(0, self._s(6)))
        tk.Label(section, text=tr.t("main.overview"), bg=th.C_BG,
                 fg=th.C_TEXT, font=self._font(FONT_CARD)).pack(side="left")
        self._overview_frame = overview
        self._cards_frame = tk.Frame(overview, bg=th.C_BG)
        self._cards_frame.grid(row=1, column=0, sticky="nsew")
        # two uniform columns: every card gets the same width and the pair
        # always fills the frame edge to edge
        self._cards_frame.columnconfigure(0, weight=1, uniform="cardcol")
        self._cards_frame.columnconfigure(1, weight=1, uniform="cardcol")
        self._no_visible_label = tk.Label(
            self._cards_frame, text=tr.t("main.no_visible_services"),
            bg=th.C_BG, fg=th.C_DIM, font=self._font(FONT_BODY), anchor="w",
            justify="left", wraplength=self._s(680))
        self._no_visible_label.grid(row=0, column=0, columnspan=2,
                                    sticky="ew", pady=(self._s(8),
                                                       self._s(8)))
        self._no_visible_label.grid_remove()
        self._build_onboarding()

        # hairline above the footer closes the content area
        footsep = tk.Frame(self.root, bg=th.C_BORDER, height=1)
        footsep.grid(row=4, column=0, sticky="ew", padx=self._s(10))

        # footer
        bar = tk.Frame(self.root, bg=th.C_BG)
        bar.grid(row=5, column=0, sticky="ew", padx=self._s(10),
                 pady=(self._s(4), 0))
        bar.columnconfigure(0, weight=1)
        self._last_update_label = tk.Label(bar, text="", anchor="w",
                                           bg=th.C_BG, fg=th.C_DIM,
                                           font=self._font(FONT_SMALL))
        self._last_update_label.grid(row=0, column=0, sticky="w")
        self._next_refresh_label = tk.Label(bar, text="", fg=th.C_DIM,
                                            anchor="e", bg=th.C_BG,
                                            font=self._font(FONT_SMALL))
        self._next_refresh_label.grid(row=0, column=1, sticky="e")

        # collapsible error strip
        strip = tk.Frame(self.root, bg=th.C_BG)
        strip.grid(row=6, column=0, sticky="ew", padx=self._s(10),
                   pady=(0, self._s(10)))
        strip.columnconfigure(0, weight=1)
        self._errors_btn = self._flat_button(strip, "", self._toggle_errors,
                                             padx=10, pady=3)
        self._errors_btn.grid(row=0, column=0, sticky="w")
        self._error_text = tk.Text(strip, height=max(2, self._s(4)),
                                   wrap="word", state="disabled", fg=th.C_ERR,
                                   relief="flat", bg=th.C_CARD,
                                   font=self._font(FONT_SMALL))
        self._error_text.grid(row=1, column=0, sticky="ew")
        self._error_text.grid_remove()

    # -- hero status strip ---------------------------------------------------
    def _build_hero(self) -> None:
        """Full-width health strip under the header: the lowest remaining
        quota percent, the overall status and per-status service counts."""
        tr = self.tr
        hero = tk.Frame(self.root, bg=th.C_BG)
        hero.grid(row=2, column=0, sticky="ew", padx=self._s(10),
                  pady=(self._s(6), self._s(2)))
        card = tk.Frame(hero, bg=th.C_CARD, highlightbackground=th.C_BORDER,
                        highlightthickness=1, padx=self._s(14),
                        pady=self._s(10))
        card.pack(fill="x")
        # aurora rule: teal → violet segment, then a hairline remainder
        rule = tk.Canvas(card, height=self._s(2), bg=th.C_CARD,
                         highlightthickness=0, bd=0)
        rule.pack(fill="x", pady=(0, self._s(8)))
        rule.bind("<Configure>", lambda _e: self._draw_hero_rule(rule))
        content = tk.Frame(card, bg=th.C_CARD)
        content.pack(fill="x")
        content.columnconfigure(1, weight=1)
        self._hero_number = tk.Label(content, text="–", bg=th.C_CARD, fg=th.C_FAINT,
                                     font=self._font(("Segoe UI", 26,
                                                      "bold")), anchor="w")
        self._hero_number.grid(row=0, column=0, sticky="w")
        self._hero_caption = tk.Label(content, text=tr.t("main.hero_lowest"),
                                      bg=th.C_CARD, fg=th.C_FAINT,
                                      font=self._font(FONT_SMALL),
                                      anchor="w")
        self._hero_caption.grid(row=1, column=0, sticky="w",
                                pady=(self._s(1), 0))
        self._hero_status = tk.Label(content, text="", bg=th.C_CARD, fg=th.C_OK,
                                     font=self._font(FONT_TITLE), anchor="w")
        self._hero_status.grid(row=0, column=1, sticky="w",
                               padx=(self._s(18), 0))
        self._hero_services = tk.Label(content, text="", bg=th.C_CARD,
                                       fg=th.C_FAINT,
                                       font=self._font(FONT_SMALL),
                                       anchor="w")
        self._hero_services.grid(row=1, column=1, sticky="w",
                                 padx=(self._s(18), 0),
                                 pady=(self._s(1), 0))
        chips = tk.Frame(content, bg=th.C_CARD)
        chips.grid(row=0, column=2, rowspan=2, sticky="e")
        self._hero_chip_labels: list[tk.Label] = []
        for color in (th.C_OK, th.C_WARN, th.C_ERR, th.C_DIM):
            chip = tk.Label(chips, text="", bg=th.C_CARD, fg=color,
                            font=self._font(FONT_SMALL))
            chip.pack(side="left", padx=(self._s(6), 0))
            self._hero_chip_labels.append(chip)
        self._hero_frame = hero

    def _draw_hero_rule(self, rule: tk.Canvas) -> None:
        """Aurora rule: teal → violet segment, then a hairline remainder."""
        try:
            w = rule.winfo_width()
            h = rule.winfo_height()
            if w < 4 or h < 1:
                return
            rule.delete("all")
            a = self._s(34)
            rule.create_rectangle(0, 0, a, h, fill=th.C_ACCENT, outline="")
            rule.create_rectangle(a + self._s(5), 0,
                                  a + self._s(5) + self._s(34), h,
                                  fill=th.C_ACCENT2, outline="")
            rule.create_rectangle(a + self._s(5) + self._s(34) + self._s(6),
                                  0, w, h, fill=th.C_BORDER, outline="")
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    def _show_hero(self, show: bool) -> None:
        hero = getattr(self, "_hero_frame", None)
        if hero is None:
            return
        if show:
            hero.grid()
        else:
            hero.grid_remove()

    def _render_hero(self, metas: list[dict]) -> None:
        """Fill the hero strip from the visible provider metas + snapshot."""
        tr = self.tr
        order = {"ok": 0, "warning": 1, "error": 2, "unavailable": 3}
        counts: dict[str, int] = {"ok": 0, "warning": 0, "error": 0,
                                  "unavailable": 0}
        worst = "ok"
        by_key: dict[tuple[str, str], list[dict]] = {}
        for r in self._snapshot.get("records", []):
            by_key.setdefault((r.get("provider", ""),
                               r.get("account_id", "main")), []).append(r)
        lowest: float | None = None
        lowest_color = th.C_FAINT
        for m in metas:
            st = m.get("status", "unavailable")
            if st in counts:
                counts[st] += 1
                if order[st] > order[worst]:
                    worst = st
            recs = by_key.get((m.get("id", ""),
                               m.get("account_id", "main")), [])
            for r in recs:
                rem = fmt.record_remaining_percent(r)
                if rem is None:
                    continue
                if lowest is None or rem < lowest:
                    lowest = rem
                    rst = r.get("status", st)
                    lowest_color = fmt.status_colors().get(rst, th.C_DIM)
        if lowest is None:
            self._hero_number["text"] = "–"
            self._hero_number["fg"] = th.C_FAINT
            self._hero_caption["text"] = ""
        else:
            self._hero_number["text"] = f"{lowest:.0f}%"
            self._hero_number["fg"] = lowest_color
            self._hero_caption["text"] = tr.t("main.hero_lowest")
        if worst == "ok":
            status_text, status_color = tr.t("main.hero_all_ok"), th.C_OK
        elif worst == "warning":
            status_text = tr.t("main.hero_warning_n", n=counts["warning"])
            status_color = th.C_WARN
        elif worst == "error":
            status_text = tr.t("main.hero_error_n", n=counts["error"])
            status_color = th.C_ERR
        else:
            status_text = tr.t("main.hero_unavailable_n",
                               n=counts["unavailable"])
            status_color = th.C_DIM
        self._hero_status["text"] = status_text
        self._hero_status["fg"] = status_color
        self._hero_services["text"] = tr.t("main.hero_services",
                                           n=len(metas))
        for chip, (key, color) in zip(
                self._hero_chip_labels,
                (("ok", th.C_OK), ("warning", th.C_WARN), ("error", th.C_ERR),
                 ("unavailable", th.C_DIM))):
            n = counts.get(key, 0)
            chip["text"] = f"● {tr.t(_STATUS_LABEL_KEY[key])} {n}" if n else ""

    def _build_onboarding(self) -> None:
        """First-run guide: night callout with an aurora rule and three
        colored quick-add buttons (Go / Zen) plus a "more models" entry that
        opens the full add-account dialog with every supported service."""
        tr = self.tr
        box = tk.Frame(self._cards_frame, bg=th.C_ONBOARD_BG,
                       highlightbackground=th.C_ONBOARD_BORDER,
                       highlightthickness=1, padx=self._s(14),
                       pady=self._s(12))
        # aurora rule: short teal→violet segment + border remainder
        # (drawn on a Canvas so it stays invisible to widget-structure tests)
        rule = tk.Canvas(box, height=self._s(2), bg=th.C_ONBOARD_BG,
                         highlightthickness=0, bd=0)
        rule.pack(fill="x", pady=(0, self._s(6)))
        rule.bind("<Configure>",
                  lambda _e: self._draw_onboarding_rule(rule))
        tk.Label(box, text=tr.t("main.onboarding.title"), bg=th.C_ONBOARD_BG,
                 fg=th.C_ACCENT2_HI, font=self._font(FONT_TITLE),
                 anchor="w").pack(fill="x")
        tk.Label(box, text=tr.t("main.onboarding.text"), bg=th.C_ONBOARD_BG,
                 fg=th.C_ONBOARD_TEXT, font=self._font(FONT_BODY), anchor="w",
                 justify="left", wraplength=self._s(640)).pack(fill="x",
                                                               pady=(self._s(4),
                                                                     0))
        btn_row = tk.Frame(box, bg=th.C_ONBOARD_BG)
        btn_row.pack(anchor="w", pady=(self._s(10), self._s(2)))
        tk.Button(btn_row, text=tr.t("main.onboarding.add_go"),
                  font=self._font(FONT_BODY), bg=th.C_BTN_GO, fg=th.C_BTN_GO_FG,
                  activebackground=th.C_BTN_GO_ACTIVE,
                  activeforeground=th.C_BTN_GO_FG,
                  relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                  padx=self._s(14), pady=self._s(6),
                  command=lambda: self._open_settings(tab="accounts")
                  ).pack(side="left")
        tk.Button(btn_row, text=tr.t("main.onboarding.add_zen"),
                  font=self._font(FONT_BODY), bg=th.C_BTN_ZEN, fg=th.C_BTN_ZEN_FG,
                  activebackground=th.C_BTN_ZEN_ACTIVE,
                  activeforeground=th.C_BTN_ZEN_FG,
                  relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                  padx=self._s(14), pady=self._s(6),
                  command=lambda: self._open_settings(tab="accounts")
                  ).pack(side="left", padx=self._s(10))
        tk.Button(btn_row, text=tr.t("main.onboarding.more_models"),
                  font=self._font(FONT_BODY), bg=th.C_BTN_MORE, fg=th.C_TEXT,
                  activebackground=th.C_BTN_MORE_ACTIVE,
                  activeforeground=th.C_TEXT,
                  relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                  padx=self._s(14), pady=self._s(6),
                  command=self._open_add_account
                  ).pack(side="left")
        self._onboarding = box

    def _draw_onboarding_rule(self, rule: tk.Canvas) -> None:
        """Redraw the onboarding aurora rule for the canvas' current width."""
        try:
            w = rule.winfo_width()
            h = rule.winfo_height()
            if w < 4 or h < 1:
                return
            rule.delete("all")
            a = self._s(30)
            rule.create_rectangle(0, 0, a, h, fill=th.C_ACCENT, outline="")
            rule.create_rectangle(a + self._s(5), 0,
                                  a + self._s(5) + self._s(30), h,
                                  fill=th.C_ACCENT2, outline="")
            rule.create_rectangle(a + self._s(5) + self._s(30) + self._s(6),
                                  0, w, h, fill=th.C_ONBOARD_BORDER, outline="")
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    def _show_onboarding(self, show: bool) -> None:
        box = getattr(self, "_onboarding", None)
        if box is None:
            return
        if show:
            box.grid(row=0, column=0, sticky="ew", pady=(0, self._s(8)))
        else:
            box.grid_remove()

    def _show_hidden_hint(self, show: bool) -> None:
        """Hint shown when services exist but none are visible on the main
        panel (all disconnected or manually hidden)."""
        label = getattr(self, "_no_visible_label", None)
        if label is None:
            return
        if show:
            label.grid()
        else:
            label.grid_remove()

    # -- event plumbing -----------------------------------------------------
    def _post(self, command: str) -> None:
        """Thread-safe command delivery (tray thread → UI thread)."""
        self._ui_queue.put(command)

    def _poll(self) -> None:
        if self._closing:
            return
        try:
            for snap in self.controller.poll():
                self._render(snap)
        except Exception:  # noqa: BLE001 - a render bug must not kill the loop
            log.exception("render failed")
        while True:
            try:
                cmd = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle_command(cmd)
            except Exception:  # noqa: BLE001 - a command bug must not kill loop
                log.exception("command %r failed", cmd)
        self._update_busy_indicator()
        self.root.after(100, self._poll)

    def _handle_command(self, cmd: str) -> None:
        if cmd == "show":
            self._show_window()
        elif cmd == "refresh":
            self.controller.start_refresh()
            self._countdown = self._interval()
        elif cmd == "settings":
            self._open_settings()
        elif cmd == "help":
            self._open_help()
        elif cmd == "activate":
            self._on_tray_activate()
        elif cmd == "quit":
            self._quit()

    # -- tray interactions --------------------------------------------------
    def _on_tray_activate(self) -> None:
        """Single-click → quick panel; double-click → toggle window."""
        now = time.monotonic()
        if now - self._last_activate < 0.45:
            self._last_activate = 0.0
            if self._activate_job is not None:
                try:
                    self.root.after_cancel(self._activate_job)
                except Exception:  # pragma: no cover - defensive
                    pass
                self._activate_job = None
            self._toggle_window()
            return
        self._last_activate = now
        if self._activate_job is not None:
            try:
                self.root.after_cancel(self._activate_job)
            except Exception:  # pragma: no cover - defensive
                pass
        self._activate_job = self.root.after(350, self._show_quick_panel)

    def _show_quick_panel(self) -> None:
        self._activate_job = None
        self.quick_panel.show(self._snapshot,
                              self.controller.settings.display_mode)

    @staticmethod
    def _cursor_pos():
        from . import hover as _hover_mod

        return _hover_mod.cursor_pos()

    def _poll_hover(self) -> None:
        """Tray-hover watcher: show/hide the preview panel from the cursor
        position (polled on the UI thread, no blocking Win32 calls)."""
        if self._closing:
            return
        try:
            self._hover.poll()
        except Exception:  # noqa: BLE001 - hover is cosmetic
            log.exception("hover poll failed")
        self.root.after(250, self._poll_hover)

    def _show_hover_panel(self) -> None:
        try:
            self.quick_panel.show(
                self._snapshot, self.controller.settings.display_mode,
                hover=True, near_rect=self.tray.icon_rect())
        except Exception:  # noqa: BLE001 - hover panel is cosmetic
            log.exception("hover panel failed")

    def _toggle_window(self) -> None:
        if self._window_visible():
            self._hide_window()
        else:
            self._show_window()

    def _window_visible(self) -> bool:
        try:
            return self.root.state() == "normal" and \
                self.root.winfo_viewable() == 1
        except Exception:  # pragma: no cover - defensive
            return True

    def _show_window(self) -> None:
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:  # pragma: no cover - defensive
            pass

    def _hide_window(self) -> None:
        try:
            self.root.withdraw()
        except Exception:  # pragma: no cover - defensive
            pass

    def _open_settings(self, tab: str | None = None) -> None:
        self._show_window()
        if self.settings_window is None:
            self.settings_window = SettingsWindow(
                self.root, self.controller, self.tr, self._on_settings_changed)
        self.settings_window.show(tab=tab)

    def _open_add_account(self) -> None:
        """"More models" entry: open the settings window and jump straight
        into the add-account dialog (the full supported-service list)."""
        self._open_settings(tab="accounts")
        if self.settings_window is not None:
            self.settings_window.open_add_account()

    def _open_help(self) -> None:
        self._show_window()
        if self.help_window is None:
            self.help_window = HelpWindow(self.root, self.tr, self.controller)
        self.help_window.show()

    def _on_settings_changed(self) -> None:
        """Settings mutated in the settings window: apply immediately."""
        theme_changed = self._theme_mode != self.controller.settings.theme
        self._theme_mode = self.controller.settings.theme
        self.tr = Translator(self.controller.settings.language)
        self.tray._tr = self.tr  # noqa: SLF001 - refresh translator
        self.quick_panel.set_translator(self.tr)
        self.alert_engine.reset()
        self.controller.rebuild()
        if theme_changed:
            # re-activate the palette + restyle ttk, then rebuild every
            # surface (main window, settings window, help, tray preview)
            self._apply_theme()
            self._on_theme_switched()
        else:
            self.rebuild_ui()
        self._countdown = self._interval()
        self.controller.start_refresh()

    def rebuild_ui(self) -> None:
        """Recreate widgets after language/display/account changes."""
        self._build_ui()
        self._render(self._snapshot)
        if self._window_visible():
            self._show_window()

    # -- refresh timing -----------------------------------------------------
    def _tick(self) -> None:
        if self._closing:
            return
        if self._countdown <= 0:
            self._countdown = self._interval()
            self.controller.start_refresh()
        self._update_countdown_label()
        self._countdown -= 1
        self.root.after(1000, self._tick)

    def _update_countdown_label(self) -> None:
        if self._next_refresh_label is None:
            return
        tr = self.tr
        if self.controller.is_busy():
            text = tr.t("main.refreshing")
        elif self._countdown == float("inf"):
            text = tr.t("main.auto_refresh_off")
        else:
            text = tr.t("main.auto_refresh_on",
                        interval=int(self._interval()),
                        countdown=max(0, int(self._countdown)))
        self._next_refresh_label["text"] = text

    def _update_busy_indicator(self) -> None:
        busy = self.controller.is_busy()
        if self._refreshing_label is not None:
            self._refreshing_label["text"] = (
                self.tr.t("main.refreshing") if busy else "")
            self._refreshing_label["fg"] = th.C_ACCENT if busy else th.C_DIM
        if self._refresh_btn is not None:
            self._refresh_btn.configure(state="disabled" if busy else "normal")
        if not busy and self._countdown == float("inf"):
            self._update_countdown_label()

    def _on_refresh_click(self) -> None:
        self.controller.start_refresh()
        self._countdown = self._interval()

    # -- rendering ----------------------------------------------------------
    def _render(self, snap: dict) -> None:
        self._rendered_once = True
        self._snapshot = snap
        self._render_cards(snap)
        self._render_footer(snap)
        self._render_errors(snap)
        self.tray.update(snap)
        self.alert_engine.check(snap, self.controller.settings)
        if self._errors_shown:
            self._sync_error_text(snap)

    def _render_cards(self, snap: dict) -> None:
        tr = self.tr
        records = snap.get("records", [])
        by_key: dict[tuple[str, str], list[dict]] = {}
        for r in records:
            by_key.setdefault((r.get("provider", ""),
                               r.get("account_id", "main")), []).append(r)
        metas = snap.get("providers", [])
        hidden = self.controller.settings.hidden_cards()

        def _key(m: dict) -> str:
            return f"{m.get('id', '?')}|{m.get('account_id', 'main')}"

        # Issue 1 + 2: the main panel shows only services the user actually
        # connected (status != "disabled") and did not manually hide.
        visible = [m for m in metas
                   if m.get("status") != "disabled" and _key(m) not in hidden]
        visible_keys = {_key(m) for m in visible}
        # drop cards that are no longer shown (deleted accounts, disconnected
        # services, manually hidden cards)
        for key in list(self._cards):
            if key not in visible_keys:
                try:
                    self._cards[key]["frame"].destroy()
                except Exception:  # pragma: no cover - defensive
                    pass
                del self._cards[key]
        if not metas:
            self._show_onboarding(True)
            self._show_hidden_hint(False)
            self._show_hero(False)
            return
        self._show_onboarding(False)
        if not visible:
            self._show_hidden_hint(True)
            self._show_hero(False)
            return
        self._show_hidden_hint(False)
        self._show_hero(True)
        self._render_hero(visible)
        mode = self.controller.settings.display_mode
        count = len(visible)
        for i, meta in enumerate(visible):
            key = _key(meta)
            recs = by_key.get((meta.get("id", ""),
                               meta.get("account_id", "main")), [])
            card = self._cards.get(key)
            if card is None:
                card = self._build_card(key, meta)
                self._cards[key] = card
            status = meta.get("status", "unavailable")
            summary = fmt.account_summary(recs)
            card["primary"]["text"] = summary["primary"]
            detail_text = summary["detail"]
            if not recs and meta.get("error"):
                detail_text = str(meta["error"])
            card["detail"]["text"] = detail_text
            card["status"]["text"] = tr.t(
                _STATUS_LABEL_KEY.get(status, "status.unavailable"))
            status_color = fmt.status_colors().get(status, th.C_DIM)
            card["status"]["fg"] = status_color
            card["status"]["bg"] = th.C_CARD
            dot = card.get("status_dot")
            if dot is not None:
                dot.configure(fg=status_color, bg=th.C_CARD)
            card["frame"]["bg"] = th.C_CARD
            # the card hairline tints with the account health; hover lifts
            # the card to the teal accent (see _build_card)
            border = th.STATUS_BORDER.get(status, th.C_BORDER)
            card["frame"]._aum_border = border  # noqa: SLF001
            card["frame"]["highlightbackground"] = border
            for child in card["frame"].winfo_children():
                try:
                    child.configure(bg=th.C_CARD)
                except Exception:  # pragma: no cover - ttk widgets
                    pass
            # balance/state cards (no percent quota rows) show their headline
            # as a big status-colored number
            has_percent = any(
                fmt.record_remaining_percent(r) is not None for r in recs)
            if has_percent:
                card["primary"].configure(font=self._font(FONT_BODY),
                                          fg=th.C_TEXT)
            else:
                card["primary"].configure(font=self._font(FONT_BIG_NUMBER))
                card["primary"]["fg"] = fmt.status_colors().get(status, th.C_OK)
            card["meta"] = meta
            self._sync_card_combo(card)
            self._update_card_quota(card, recs, status, mode)
            # cards scale with the window: equal-width uniform columns and
            # the odd last card spans the full width so no blank slot is
            # left behind; cards keep their natural height (top-aligned) —
            # vertical slack stays in the page background instead of a
            # stretched hole inside the card
            row = i // 2
            span = 2 if (count % 2 == 1 and i == count - 1) else 1
            card["frame"].grid(row=row, column=i % 2, columnspan=span,
                               sticky="new", padx=self._s(4),
                               pady=self._s(4))
            self._cards_frame.rowconfigure(row, weight=1)

    def _update_card_quota(self, card: dict, recs: list[dict], status: str,
                           mode: str) -> None:
        """Render one labeled quota row per percent record of the account
        (e.g. 5h / weekly / monthly): a progress bar in "bar" mode or a
        remaining-percentage label in "percent" mode, plus the window's reset
        time.  Accounts without a percent quota (money/state) hide the rows
        in both modes."""
        tr = self.tr
        bg = th.C_CARD
        current: list[tuple[str, float, dict]] = []
        for r in recs:
            remaining = fmt.record_remaining_percent(r)
            if remaining is None:
                continue
            current.append((str(r.get("resource", "?")), remaining, r))
        keep = {item[0] for item in current}
        for resource in list(card["quota_widgets"]):
            if resource not in keep:
                try:
                    card["quota_widgets"][resource]["frame"].destroy()
                except Exception:  # pragma: no cover - defensive
                    pass
                del card["quota_widgets"][resource]
        container = card["quota_rows"]
        if not current:
            container.grid_remove()
            card["quota_bar"] = None
            card["quota_label"] = None
            return
        container.grid()
        # the most critical window keeps the legacy quota_bar/quota_label
        # aliases (what the card used to show on its own)
        most_critical = min(current, key=lambda item: item[1])[0]
        for idx, (resource, remaining, r) in enumerate(current):
            row = card["quota_widgets"].get(resource)
            if row is None:
                row = self._build_quota_row(container, resource)
                card["quota_widgets"][resource] = row
            row["frame"].configure(bg=bg)
            row["frame"].grid(row=idx, column=0, sticky="ew",
                              pady=(self._s(1), 0))
            row["label"].configure(bg=bg)
            color = fmt.status_colors().get(r.get("status", status), th.C_DIM)
            if mode == "percent":
                row["bar"].grid_remove()
                row["pct"].grid()
                row["pct"]["text"] = tr.t("main.remaining_pct",
                                          pct=f"{remaining:.0f}%")
                row["pct"]["fg"] = color
            else:
                row["pct"].grid_remove()
                row["bar"].grid()
                row["bar"].set(remaining / 100.0, color, bg)
            row["reset"]["text"] = tr.t(
                "main.reset_at",
                when=fmt.fmt_reset_short(r.get("reset_at")))
            if resource == most_critical:
                card["quota_bar"] = row["bar"]
                card["quota_label"] = row["pct"]

    def _build_quota_row(self, parent, resource: str) -> dict:
        """One labeled quota row:
        [resource label] [progress bar | percent] [reset time].

        Column 1 carries the weight so the bar scales with the window width
        (QuotaBar redraws on <Configure>) — no fixed-width gap remains."""
        row = tk.Frame(parent, bg=th.C_CARD)
        row.columnconfigure(1, weight=1)
        label = tk.Label(row, text=fmt.resource_label(resource),
                         width=self._s(9), anchor="w", bg=th.C_CARD, fg=th.C_DIM,
                         font=self._font(FONT_BODY))
        label.grid(row=0, column=0, sticky="w")
        bar = _QuotaBar(row, height=self._s(14), width=self._s(140))
        bar.grid(row=0, column=1, sticky="ew", padx=(self._s(4), 0))
        pct = tk.Label(row, text="", anchor="center", bg=th.C_CARD,
                       font=self._font(("Segoe UI", 10, "bold")))
        pct.grid(row=0, column=1, sticky="ew", padx=(self._s(4), 0))
        reset = tk.Label(row, text="", anchor="e", bg=th.C_CARD, fg=th.C_FAINT,
                         font=self._font(FONT_SMALL))
        reset.grid(row=0, column=2, sticky="e", padx=(self._s(6), 0))
        return {"frame": row, "label": label, "bar": bar, "pct": pct,
                "reset": reset}

    def _build_card(self, key: str, meta: dict) -> dict:
        tr = self.tr
        # compact card: tight padding + tight line spacing; rows are not
        # weighted, so content sits top-aligned and the lines never spread
        # apart when the card gets tall (window at min size / few cards)
        frame = tk.Frame(self._cards_frame, bg=th.C_CARD,
                         highlightbackground=th.C_BORDER,
                         highlightthickness=1, padx=self._s(10),
                         pady=self._s(5))
        # hover: the card lifts (surface brightens, border turns teal) and
        # the whole card is clickable -> hand cursor; leaving restores the
        # per-status border stored by _render_cards
        frame.bind("<Enter>", lambda _e: frame.configure(
            bg=th.C_CARD_HI, highlightbackground=th.C_HOVER))
        frame.bind("<Leave>", lambda _e: frame.configure(
            bg=th.C_CARD,
            highlightbackground=getattr(frame, "_aum_border", th.C_BORDER)))
        frame.configure(cursor="hand2")
        frame.columnconfigure(1, weight=1)
        head = tk.Frame(frame, bg=th.C_CARD)
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        head.columnconfigure(1, weight=1)
        provider = tk.Label(head, text=str(meta.get("account", "?")),
                            font=self._font(FONT_CARD), anchor="w",
                            bg=th.C_CARD, fg=th.C_TEXT)
        provider.grid(row=0, column=0, sticky="w")
        # account selector (multi-account providers): sets the "current"
        # account, same behaviour the details panel used to offer
        pid = str(meta.get("id", ""))
        accounts = self.controller.account_names(pid)
        combo = None
        combo_var = tk.StringVar()
        if len(accounts) > 1:
            tk.Label(head, text=tr.t("main.account_selector"), bg=th.C_CARD,
                     fg=th.C_DIM, font=self._font(FONT_SMALL)).grid(
                row=0, column=1, sticky="e", padx=(self._s(10), 0))
            combo = ttk.Combobox(
                head, state="readonly", width=self._s(14),
                textvariable=combo_var,
                values=[a["name"] for a in accounts])
            combo.grid(row=0, column=2, sticky="e", padx=(self._s(6), 0))
            active = self.controller.settings.active_account(pid)
            for i, a in enumerate(accounts):
                if a["id"] == active:
                    combo.current(i)
                    break
            if combo.current() < 0:
                combo.current(0)
            combo.bind("<<ComboboxSelected>>",
                       lambda e: self._on_account_switch(pid, combo))
        primary = tk.Label(frame, text="-", font=self._font(FONT_BODY),
                           anchor="w", bg=th.C_CARD, fg=th.C_TEXT)
        primary.grid(row=1, column=0, columnspan=2, sticky="ew",
                     pady=(self._s(1), 0))
        quota_rows = tk.Frame(frame, bg=th.C_CARD)
        quota_rows.grid(row=2, column=0, columnspan=2, sticky="ew",
                        pady=(self._s(2), 0))
        # status row: colored status dot + label on the left, details button
        # on the right
        status_cell = tk.Frame(frame, bg=th.C_CARD)
        status_cell.grid(row=3, column=0, sticky="w", pady=(self._s(2), 0))
        dot = tk.Label(status_cell, text="●", bg=th.C_CARD, fg=th.C_DIM,
                       font=self._font(("Segoe UI", 7)))
        dot.pack(side="left")
        status = tk.Label(status_cell, text="-", anchor="w", bg=th.C_CARD,
                          fg=th.C_DIM, font=self._font(FONT_SMALL))
        status.pack(side="left", padx=(self._s(4), 0))
        detail = tk.Label(frame, text="", anchor="w", bg=th.C_CARD,
                          fg=th.C_FAINT, font=self._font(FONT_SMALL))
        detail.grid(row=4, column=0, columnspan=2, sticky="w",
                    pady=(self._s(1), 0))
        button = self._flat_button(
            frame, tr.t("main.view_details"),
            lambda: self._show_detail_dialog(meta.get("id", ""),
                                             meta.get("account_id", "main")),
            padx=10, pady=3)
        button.grid(row=3, column=1, sticky="e", pady=(self._s(2), 0))
        frame.bind("<Button-1>", lambda e: self._show_detail_dialog(
            meta.get("id", ""), meta.get("account_id", "main")))
        return {"frame": frame, "primary": primary, "detail": detail,
                "status": status, "status_dot": dot, "button": button,
                "meta": meta, "combo": combo,
                "quota_rows": quota_rows, "quota_widgets": {},
                "quota_bar": None, "quota_label": None}

    def _sync_card_combo(self, card: dict) -> None:
        """Keep the card's account selector aligned with the active account
        (it can change from Settings → Accounts → 设为当前)."""
        combo = card.get("combo")
        if combo is None:
            return
        pid = str(card["meta"].get("id", ""))
        active = self.controller.settings.active_account(pid)
        accounts = self.controller.account_names(pid)
        for i, a in enumerate(accounts):
            if a["id"] == active:
                try:
                    if combo.current() != i:
                        combo.current(i)
                except Exception:  # pragma: no cover - defensive
                    pass
                return

    def _on_account_switch(self, pid: str, combo: ttk.Combobox) -> None:
        accounts = self.controller.account_names(pid)
        idx = combo.current()
        if 0 <= idx < len(accounts):
            self.controller.set_active_account(pid, accounts[idx]["id"])
            self._render(self._snapshot)

    # -- detail dialog ------------------------------------------------------
    def _show_detail_dialog(self, provider: str, account_id: str) -> None:
        tr = self.tr
        win = tk.Toplevel(self.root)
        account_name = account_id
        for m in self._snapshot.get("providers", []):
            if m.get("id") == provider and m.get("account_id") == account_id:
                account_name = str(m.get("account", account_id))
        win.title(tr.t("detail.title", account=account_name))
        win.geometry("640x420")
        win.minsize(480, 300)
        win.transient(self.root)
        win.configure(bg=th.C_BG)
        _round_corners(win)
        _dark_title_bar(win, dark=th.current.dark)
        records = [r for r in self._snapshot.get("records", [])
                   if r.get("provider") == provider
                   and r.get("account_id", "main") == account_id]
        failures = [f for f in self._snapshot.get("failures", [])
                    if f.get("provider") == provider
                    and f.get("account_id", "main") == account_id]

        body = ttk.Frame(win, padding=10)
        body.pack(fill="both", expand=True)
        if not records and not failures:
            ttk.Label(body, text=tr.t("detail.no_data"), wraplength=560,
                      justify="left").pack(anchor="w")
            ttk.Button(win, text=tr.t("common.close"),
                       command=win.destroy).pack(pady=(0, 10))
            return
        if failures:
            ttk.Label(body, text=tr.t("detail.fetch_failed"),
                      foreground=th.C_ERR).pack(anchor="w", pady=(0, 6))
            for f in failures:
                ttk.Label(body, text=f"  {f.get('error') or '?'}",
                          wraplength=560, justify="left").pack(anchor="w")
        for r in records:
            frame = ttk.LabelFrame(body, text=fmt.resource_label(
                str(r.get("resource", ""))), padding=8)
            frame.pack(fill="x", pady=4)
            frame.columnconfigure(1, weight=1)
            rows = [
                (tr.t("detail.used"), fmt.num(r.get("used"))),
                (tr.t("detail.limit"), fmt.num(r.get("limit"))),
                (tr.t("detail.remaining"), fmt.num(r.get("remaining"))),
                (tr.t("detail.percentage"), fmt.fmt_pct(r.get("percentage"))),
                (tr.t("detail.reset"), fmt.fmt_reset(r.get("reset_at"))),
                (tr.t("detail.status"), tr.t(_STATUS_LABEL_KEY.get(
                    r.get("status", "unavailable"), "status.unavailable"))),
            ]
            for i, (label, value) in enumerate(rows):
                ttk.Label(frame, text=label).grid(row=i, column=0, sticky="w",
                                                  padx=(0, 12))
                ttk.Label(frame, text=value).grid(row=i, column=1, sticky="w")
            if r.get("error"):
                ttk.Label(frame, text=tr.t("detail.error")).grid(
                    row=len(rows), column=0, sticky="nw", padx=(0, 12))
                ttk.Label(frame, text=str(r.get("error")), wraplength=420,
                          justify="left", foreground=th.C_ERR).grid(
                    row=len(rows), column=1, sticky="w")
            meta = r.get("meta") or {}
            billing = meta.get("billing_url")
            extras = []
            for k in ("currency", "balance_state", "probe_model"):
                if meta.get(k) is not None:
                    extras.append(f"{k}: {meta.get(k)}")
            if extras:
                ttk.Label(frame, text=tr.t("detail.meta")).grid(
                    row=len(rows) + 1, column=0, sticky="nw", padx=(0, 12))
                ttk.Label(frame, text="\n".join(extras), wraplength=420,
                          justify="left", foreground=th.C_DIM).grid(
                    row=len(rows) + 1, column=1, sticky="w")
            if billing:
                ttk.Label(frame, text=tr.t("detail.billing_url",
                                           url=billing), wraplength=460,
                          foreground=th.C_LINK).grid(
                    row=len(rows) + 2, column=0, columnspan=2, sticky="w",
                    pady=(4, 0))
        ttk.Button(win, text=tr.t("common.close"),
                   command=win.destroy).pack(pady=(0, 10))

    # -- footer / errors ----------------------------------------------------
    def _render_footer(self, snap: dict) -> None:
        tr = self.tr
        refresh = snap.get("refresh") or {}
        upd = fmt.fmt_dt_iso(snap.get("updated_at"))
        fin = fmt.fmt_dt_iso(refresh.get("finished_at"))
        if refresh.get("error"):
            self._last_update_label["text"] = tr.t(
                "main.last_update_failed", when=upd)
            self._last_update_label["fg"] = th.C_ERR
        else:
            text = tr.t("main.last_update", when=upd)
            if fin != "-":
                text += "  " + tr.t("main.refreshed_at", when=fin)
            self._last_update_label["text"] = text
            self._last_update_label["fg"] = th.C_DIM

    def _toggle_errors(self) -> None:
        self._errors_shown = not self._errors_shown
        if self._errors_shown:
            self._error_text.grid()
            self._sync_error_text(self._snapshot)
        else:
            self._error_text.grid_remove()

    def _sync_error_text(self, snap: dict) -> None:
        lines: list[str] = []
        refresh = snap.get("refresh") or {}
        if refresh.get("error"):
            lines.append(f"{self.tr.t('main.errors_title')}: {refresh['error']}")
        for f in snap.get("failures", []):
            name = f.get("account", f.get("provider", "?"))
            lines.append(f"{name}: {f.get('error') or 'unknown error'}")
        for r in snap.get("records", []):
            if r.get("status") not in ("ok", "warning") and r.get("error"):
                lines.append(
                    f"{r.get('account', '?')} "
                    f"{fmt.resource_label(r.get('resource', ''))}: {r['error']}")
        text = self._error_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        if lines:
            text.insert("1.0", "\n".join(lines))
        text.configure(state="disabled")
        if not lines:
            self._errors_shown = False
            self._error_text.grid_remove()

    def _render_errors(self, snap: dict) -> None:
        n = len(snap.get("failures", [])) + sum(
            1 for r in snap.get("records", [])
            if r.get("status") not in ("ok", "warning"))
        self._errors_btn["text"] = tr_errors(self.tr, n)
        # tint the errors button: soft red when there is something to see
        btn = self._errors_btn
        if n > 0:
            bg, hover, fg = th.ERR_BTN_BG, th.ERR_BTN_HI, th.C_ERR
        else:
            bg, hover, fg = th.C_BTN_SOFT, th.C_BTN_SOFT_ACTIVE, th.C_DIM
        btn.configure(bg=bg, fg=fg, activebackground=hover,
                      activeforeground=fg)
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))

    def _notify_alert(self, title: str, message: str) -> None:
        self.tray.notify(title, message)

    # -- lifecycle -----------------------------------------------------------
    def _on_window_close(self) -> None:
        if self.controller.settings.minimize_to_tray and self.tray.active:
            self._hide_window()
        else:
            self._quit()

    def _smoke_exit(self) -> None:
        log.info("GUI_SMOKE_OK rendered=%s", self._rendered_once)
        self._quit()

    def _quit(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            if self._activate_job is not None:
                self.root.after_cancel(self._activate_job)
        except Exception:  # pragma: no cover - defensive
            pass
        if self._resize_job is not None:
            try:
                self.root.after_cancel(self._resize_job)
            except Exception:  # pragma: no cover - defensive
                pass
            self._resize_job = None
        self.quick_panel.destroy()
        self.tray.stop()
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001 - best-effort
            pass

    def run(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)
        self.root.mainloop()


def tr_errors(tr: Translator, n: int) -> str:
    if n <= 0:
        return tr.t("main.errors_none")
    return tr.t("main.errors_n", n=n)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="AIUsageMonitor",
        description="AI Usage Monitor desktop dashboard (GUI).",
    )
    ap.add_argument("--config", help="path to JSON config file (or $AUM_CONFIG)")
    ap.add_argument("--refresh", type=float, metavar="SECONDS",
                    help="auto-refresh interval (default 300; min 15)")
    ap.add_argument("--no-tray", action="store_true",
                    help="disable the system-tray icon")
    ap.add_argument("--no-auto-refresh", action="store_true",
                    help="disable periodic auto-refresh")
    ap.add_argument("--minimized", action="store_true",
                    help="start hidden in the tray (autostart)")
    ap.add_argument("--smoke-test", nargs="?", const=4.0, type=float,
                    metavar="SECONDS",
                    help="auto-close after SECONDS (startup verification)")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except Exception:  # noqa: BLE001 - windowed EXE has no console
        log.exception("fatal error")
        return 1


def _main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    _setup_logging()
    log.info("GUI starting (argv=%s, frozen=%s)", argv,
             getattr(sys, "frozen", False))
    if _already_running():
        _show_message(TITLE,
                      "AI Usage Monitor 已在运行 / is already running.")
        return 0
    _enable_dpi_awareness()
    try:
        root = tk.Tk()
    except tk.TclError as e:
        log.error("tkinter init failed: %s", e)
        _show_message(TITLE, f"Cannot initialize the GUI: {e}")
        return 1
    root.protocol("WM_DELETE_WINDOW", lambda: None)  # replaced in run()
    controller = UsageController(
        config_path=args.config, refresh_interval=args.refresh,
    )
    app = DashboardApp(
        root, controller,
        tray=not args.no_tray,
        auto_refresh=not args.no_auto_refresh,
        smoke_test=args.smoke_test is not None,
        smoke_seconds=args.smoke_test or 4.0,
        minimized=args.minimized,
    )
    app.run()
    log.info("GUI exited")
    return 0


if __name__ == "__main__":
    sys.exit(main())
