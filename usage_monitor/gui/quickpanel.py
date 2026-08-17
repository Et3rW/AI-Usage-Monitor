"""Tray hover preview panel (theme-aware, percent-only).

Shown while the mouse hovers the tray icon (see gui/hover.py) — or on a
single left click as a fallback.  A small always-on-top panel with a
polished look: rounded corners (Windows 11 DWM), a hairline border, an
aurora gauge in the header with a teal→violet underline, one line per
account (with a status dot) and one line per quota window with the
remaining percentage.  No progress bars, no technical detail.  A compact
footer offers "open main window" / "refresh" so the panel is useful on its
own.

The panel follows the app theme (dark "Aurora Night" / light "Aurora Day");
colors are read from the *current* theme at build time, so a theme switch
rebuilds the panel in the new palette on its next show.

In hover mode the panel follows the cursor: it hides when the mouse leaves
both the tray icon and the panel.  In click mode it auto-closes after a few
seconds or when it loses focus, so it never gets in the way.
"""

from __future__ import annotations

import logging
import math
import tkinter as tk

from . import fx
from . import theme as th

log = logging.getLogger(__name__)

_AUTO_CLOSE_MS = 10_000
_GAUGE = 22


def _P(name: str) -> str:
    """Read a panel color from the *current* theme (resolved at call time,
    so rebuilds after a theme switch pick up the new palette)."""
    return getattr(th.current, name)


def _status_color(status: str) -> str:
    from . import format as fmt

    return fmt.status_colors().get(status, th.current.C_TEXT)


class QuickPanel:
    def __init__(self, root: tk.Tk, tr, post):
        self._root = root
        self._tr = tr
        self._post = post
        self._window: tk.Toplevel | None = None
        self._close_job: str | None = None
        self._labels: list[tuple[tk.Label, tk.Label]] = []
        self._quota_widgets: list[tuple[tk.Label, tk.Label]] = []
        self._body: tk.Frame | None = None

    def set_translator(self, tr) -> None:
        self._tr = tr
        self._window = None  # rebuilt with the new language on next show

    def visible(self) -> bool:
        return (self._window is not None
                and self._window.winfo_exists()
                and self._window.state() == "normal")

    def rect(self):
        """Screen rectangle (left, top, right, bottom) or None when hidden."""
        if not self.visible():
            return None
        win = self._window
        w = win.winfo_width()
        h = win.winfo_height()
        if w <= 1 or h <= 1:
            return None
        x = win.winfo_rootx()
        y = win.winfo_rooty()
        return (x, y, x + w, y + h)

    def _build(self) -> tk.Toplevel:
        win = tk.Toplevel(self._root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        fx.round_corners(win)
        win.configure(bg=_P("PANEL_BORDER"))  # shows as a 1 px hairline border
        outer = tk.Frame(win, bg=_P("PANEL_BORDER"), padx=1, pady=1)
        outer.pack(fill="both", expand=True)
        body = tk.Frame(outer, bg=_P("PANEL_BG"), padx=14, pady=10)
        body.pack(fill="both", expand=True)

        # header: mini gauge + title + close
        head = tk.Frame(body, bg=_P("PANEL_BG"))
        head.pack(fill="x")
        self._gauge = tk.Canvas(head, width=_GAUGE, height=_GAUGE, bg=_P("PANEL_BG"),
                                highlightthickness=0, bd=0)
        self._gauge.pack(side="left")
        tk.Label(head, text=self._tr.t("panel.title"), bg=_P("PANEL_BG"),
                 fg=_P("PANEL_TEXT"), font=("Segoe UI", 10, "bold")).pack(
            side="left", padx=(8, 0))
        tk.Button(head, text="×", command=self.hide, relief="flat",
                  bg=_P("PANEL_BG"), fg=_P("PANEL_DIM"), activebackground=_P("PANEL_BG_HOVER"),
                  activeforeground=_P("PANEL_TEXT"), bd=0, highlightthickness=0,
                  font=("Segoe UI", 10), padx=4, pady=0).pack(side="right")
        # aurora underline: teal → violet segment + hairline remainder
        underline = tk.Frame(body, bg=_P("PANEL_BG"))
        underline.pack(fill="x", pady=(6, 0))
        tk.Frame(underline, bg=_P("C_ACCENT"), width=26, height=1).pack(side="left")
        tk.Frame(underline, bg=_P("C_ACCENT2"), width=26, height=1).pack(
            side="left", padx=(5, 0))
        tk.Frame(underline, bg=_P("PANEL_SEP"), height=1).pack(side="left", fill="x",
                                                    expand=True)

        self._labels = []
        self._quota_widgets = []
        self._body = tk.Frame(body, bg=_P("PANEL_BG"))
        self._body.pack(fill="both", expand=True, pady=(6, 0))

        # footer: quick actions so the panel works on its own
        foot = tk.Frame(body, bg=_P("PANEL_BG"))
        foot.pack(fill="x", pady=(8, 0))
        tk.Frame(foot, bg=_P("PANEL_SEP"), height=1).pack(fill="x", pady=(0, 6))
        btn_row = tk.Frame(foot, bg=_P("PANEL_BG"))
        btn_row.pack(fill="x")
        self._footer_btn(btn_row, "panel.open", "show").pack(side="left")
        self._footer_btn(btn_row, "panel.refresh", "refresh").pack(
            side="left", padx=(6, 0))

        win.bind("<Escape>", lambda e: self.hide())
        win.bind("<FocusOut>", lambda e: self.hide())
        return win

    def _footer_btn(self, parent, key: str, command: str) -> tk.Button:
        """Small flat theme button posting a command to the app."""
        btn = tk.Button(parent, text=self._tr.t(key),
                        command=lambda: self._post(command),
                        relief="flat", bd=0, highlightthickness=0,
                        bg=_P("PANEL_BTN"), fg=_P("PANEL_TEXT"), activebackground=_P("PANEL_BTN_ACTIVE"),
                        activeforeground=_P("PANEL_TEXT"), cursor="hand2",
                        font=("Segoe UI", 8), padx=8, pady=3)
        return btn

    def _draw_gauge(self) -> None:
        """Mini gauge in the header: 180° arc + needle at 30%."""
        c = self._gauge
        if c is None:
            return
        c.delete("all")
        s = _GAUGE
        m = 2
        r = s / 2 - m - 1
        c.create_arc(m, m, s - m, s - m, start=180, extent=180, style="arc",
                     outline=_P("C_ACCENT2"), width=max(2, s // 9))
        ang = math.radians(180 + 180 * 0.3)
        x = s / 2 + (r - 1) * math.cos(ang)
        y = s / 2 + (r - 1) * math.sin(ang)
        c.create_line(s / 2, s / 2, x, y, fill=_P("C_ACCENT"),
                      width=max(2, s // 9), capstyle="round")
        c.create_oval(s / 2 - 1.5, s / 2 - 1.5, s / 2 + 1.5, s / 2 + 1.5,
                      fill=_P("C_ACCENT"), outline="")

    def show(self, snapshot: dict, display_mode: str = "bar", *,
             hover: bool = False, near_rect=None) -> None:
        """Show the panel.  ``hover=True``: no focus steal and no auto-close
        (the hover watcher hides it when the mouse leaves); ``near_rect``
        positions the panel next to the tray icon (hover mode)."""
        try:
            if self._window is None or not self._window.winfo_exists():
                self._window = self._build()
            win = self._window
            self._render(win, snapshot)
            self._draw_gauge()
            win.update_idletasks()
            width = win.winfo_reqwidth()
            height = win.winfo_reqheight()
            screen_w = win.winfo_screenwidth()
            screen_h = win.winfo_screenheight()
            if near_rect is not None:
                left, top, _right, _bottom = near_rect
                x = max(4, min(left, screen_w - width - 4))
                y = top - height - 8
                if y < 0:
                    y = min(screen_h - height - 4, _bottom + 8)
            else:
                x = max(0, screen_w - width - 24)
                y = max(0, screen_h - height - 80)  # above the taskbar area
            win.geometry(f"{width}x{height}+{x}+{y}")
            win.deiconify()
            fx.fade_in(win)
            if not hover:
                win.focus_force()
                self._schedule_close()
        except Exception as e:  # noqa: BLE001 - panel is cosmetic
            log.debug("quick panel failed: %s", e)

    def _render(self, win: tk.Toplevel, snapshot: dict) -> None:
        from . import format as fmt

        body = self._body
        for child in body.winfo_children():
            child.destroy()
        self._labels = []
        self._quota_widgets = []
        records = snapshot.get("records", [])
        by_key: dict[tuple[str, str], list[dict]] = {}
        for r in records:
            by_key.setdefault((r.get("provider", ""),
                               r.get("account_id", "main")), []).append(r)
        shown = 0
        providers = [m for m in snapshot.get("providers", [])
                     if m.get("enabled", True)
                     and m.get("status") != "disabled"]
        for idx, meta in enumerate(providers):
            recs = by_key.get((meta.get("id", ""),
                               meta.get("account_id", "main")), [])
            if idx > 0:
                tk.Frame(body, bg=_P("PANEL_SEP"), height=1).pack(fill="x",
                                                       pady=(6, 5))
            # account row: status dot + name
            acct = tk.Frame(body, bg=_P("PANEL_BG"))
            acct.pack(fill="x")
            status = meta.get("status", "unavailable")
            tk.Label(acct, text="●", bg=_P("PANEL_BG"),
                     fg=_status_color(status),
                     font=("Segoe UI", 7)).pack(side="left")
            name = tk.Label(acct, text=str(meta.get("account", "?")),
                            anchor="w", bg=_P("PANEL_BG"), fg=_P("PANEL_TEXT"),
                            font=("Segoe UI", 9, "bold"))
            name.pack(side="left", padx=(5, 0))
            percent_rows = 0
            for r in recs:
                remaining = fmt.record_remaining_percent(r)
                if remaining is None:
                    continue
                percent_rows += 1
                qrow = tk.Frame(body, bg=_P("PANEL_BG"))
                qrow.pack(fill="x", pady=(1, 0))
                qlabel = tk.Label(qrow, width=10, anchor="w", bg=_P("PANEL_BG"),
                                  fg=_P("PANEL_DIM"), font=("Segoe UI", 8),
                                  text=fmt.resource_label(
                                      str(r.get("resource", "?"))))
                qlabel.pack(side="left", padx=(14, 0))
                qvalue = tk.Label(
                    qrow, text=self._tr.t("main.remaining_pct",
                                          pct=f"{remaining:.0f}%"),
                    anchor="w", bg=_P("PANEL_BG"), fg=_P("PANEL_TEXT"),
                    font=("Segoe UI", 8))
                qvalue.pack(side="left", padx=(8, 0))
                self._quota_widgets.append((qlabel, qvalue))
            if percent_rows == 0:
                # money/state accounts: show the headline metric instead
                summary = fmt.account_summary(recs)
                value = tk.Label(acct, text=summary["primary"], anchor="w",
                                 bg=_P("PANEL_BG"), fg=_status_color(summary["status"]),
                                 font=("Segoe UI", 9))
                value.pack(side="right", padx=(8, 0))
                self._labels.append((name, value))
            else:
                self._labels.append((name, None))
            shown += 1
        if shown == 0:
            tk.Label(body, text=self._tr.t("panel.no_data"), bg=_P("PANEL_BG"),
                     fg=_P("PANEL_DIM")).pack(anchor="w", pady=4)

    def _schedule_close(self) -> None:
        if self._close_job is not None:
            try:
                self._root.after_cancel(self._close_job)
            except Exception:  # pragma: no cover - defensive
                pass
        self._close_job = self._root.after(_AUTO_CLOSE_MS, self.hide)

    def hide(self) -> None:
        if self._close_job is not None:
            try:
                self._root.after_cancel(self._close_job)
            except Exception:  # pragma: no cover - defensive
                pass
            self._close_job = None
        if self._window is not None:
            try:
                self._window.withdraw()
            except Exception:  # pragma: no cover - already gone
                pass

    def destroy(self) -> None:
        self.hide()
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # pragma: no cover - already gone
                pass
            self._window = None
