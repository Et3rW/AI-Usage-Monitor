"""Small quota progress bar widget, shared by the main window cards and the
tray quick panel.  Fill = remaining quota fraction (1.0 → full).

Aurora Night style: a soft capsule-shaped track with a status-colored
capsule fill and a subtle glass highlight along the top of the fill; the
fill color is chosen by the caller from the record / provider status.
"""

from __future__ import annotations

import tkinter as tk

from . import theme as th


def _tint(hex_color: str, amount: float) -> str:
    """Lighten a #rrggbb color by ``amount`` (0..1) toward white."""
    try:
        r = int(hex_color[1:3], 16)
        g = int(hex_color[3:5], 16)
        b = int(hex_color[5:7], 16)
    except (ValueError, IndexError):  # pragma: no cover - defensive
        return hex_color
    t = max(0.0, min(1.0, amount))
    return "#%02x%02x%02x" % (
        int(round(r + (255 - r) * t)),
        int(round(g + (255 - g) * t)),
        int(round(b + (255 - b) * t)),
    )


class QuotaBar(tk.Canvas):
    """Small colored progress bar whose fill = remaining quota fraction.

    Themeable (bg/track) so the dark and light surfaces can use the same
    widget.  Track and fill are drawn as rounded capsules (radius = half
    the height) with a glassy top highlight on the fill.  When no colors
    are given they default to the *current* theme's card surface / bar
    track (resolved at construction time)."""

    def __init__(self, master, height: int = 14, width: int = 140,
                 bg: str | None = None, track: str | None = None):
        super().__init__(master, height=height, width=width,
                         bg=bg or th.C_CARD, highlightthickness=0, bd=0)
        self._fraction = 0.0
        self._color = th.C_DIM
        self._track = track or th.C_BAR_BG
        self.bind("<Configure>", lambda _e: self._draw())

    def set(self, fraction: float, color: str, bg: str) -> None:
        self._fraction = max(0.0, min(1.0, float(fraction)))
        self._color = color
        self.configure(bg=bg)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 4 or h < 2:
            return
        r = max(1, h // 2)
        self._round_rect(0, 0, w, h, r, self._track)
        fill_w = max(2, int(round(w * self._fraction)))
        if fill_w >= 2 * r:
            # enough room for a full capsule end
            self._round_rect(0, 0, fill_w, h, r, self._color)
        else:
            # sliver: plain rectangle so tiny fractions stay visible
            self.create_rectangle(0, 0, fill_w, h, fill=self._color,
                                  outline="")
        # glass highlight along the top half of the fill
        if fill_w >= 6 and h >= 6:
            hr = max(1, h // 4)
            self._round_rect(max(1, fill_w // 6), 1,
                             max(2, fill_w - 1), max(2, h // 2 + 1),
                             hr, _tint(self._color, 0.38))

    def _round_rect(self, x1, y1, x2, y2, r, fill: str) -> None:
        """Draw a filled rectangle with rounded corners on the canvas."""
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        if r <= 0:
            self.create_rectangle(x1, y1, x2, y2, fill=fill, outline="")
            return
        d = 2 * r
        self.create_arc(x1, y1, x1 + d, y1 + d, start=90, extent=90,
                        fill=fill, outline="")
        self.create_arc(x2 - d, y1, x2, y1 + d, start=0, extent=90,
                        fill=fill, outline="")
        self.create_arc(x2 - d, y2 - d, x2, y2, start=270, extent=90,
                        fill=fill, outline="")
        self.create_arc(x1, y2 - d, x1 + d, y2, start=180, extent=90,
                        fill=fill, outline="")
        self.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="")
        self.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline="")
