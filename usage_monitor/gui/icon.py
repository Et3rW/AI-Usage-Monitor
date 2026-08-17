"""In-memory icon generation — no image assets to bundle.

Draws a "usage gauge" tile with Pillow (available in the packaged
environment): a deep night-navy rounded tile with a soft shadow, an aurora
teal gauge arc, a violet inner ring, a 100% tick and a bright teal needle.
Used for the tray icon, the window icon and the EXE icon.  Every function
degrades gracefully when Pillow is missing.
"""

from __future__ import annotations

import logging
import math

log = logging.getLogger(__name__)

_TILE_TOP = (22, 34, 60)         # night navy (top)
_TILE_BOTTOM = (7, 10, 18)       # near-black navy (bottom)
_ARC = (255, 255, 255, 240)      # gauge arc
_ARC_SOFT = (139, 92, 246, 200)  # aurora violet inner accent ring
_NEEDLE = (45, 212, 191)         # aurora teal needle
_PIVOT = (255, 255, 255, 255)    # needle pivot dot
_SHADOW = (0, 0, 0, 150)         # drop shadow

# needle position: 30% of the gauge (matches the app's "still healthy" feel)
_NEEDLE_FRACTION = 0.3


def _lerp(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _gradient(size: int, top: tuple, bottom: tuple):
    """Vertical gradient image (RGB) of the given square size."""
    from PIL import Image

    line = Image.new("RGB", (1, size))
    for y in range(size):
        line.putpixel((0, y), _lerp(top, bottom,
                                    y / max(1, size - 1)))
    return line.resize((size, size))


def make_icon_image(size: int = 64):
    """Return a PIL RGBA image: rounded gradient tile with a usage gauge."""
    from PIL import Image, ImageDraw, ImageFilter

    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    m = max(2, s // 16)
    rad = max(3, s // 5)

    # soft drop shadow (skip below 32 px where it turns into noise)
    if s >= 32:
        off = max(1, s // 24)
        sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle(
            (m, m + off, s - m, s - m + off), radius=rad, fill=_SHADOW)
        sh = sh.filter(ImageFilter.GaussianBlur(max(1.0, s / 24)))
        img.alpha_composite(sh)

    # rounded gradient tile
    inner = s - 2 * m
    tile = Image.new("RGBA", (inner, inner), (0, 0, 0, 0))
    mask = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, inner - 1, inner - 1), radius=rad, fill=255)
    tile.paste(_gradient(inner, _TILE_TOP, _TILE_BOTTOM), (0, 0), mask)
    img.alpha_composite(tile, (m, m))

    # gauge: 180° arc over the top half + a faint inner accent ring
    d = ImageDraw.Draw(img)
    cx = cy = s / 2.0
    r = s * 0.30
    bbox = (cx - r, cy - r, cx + r, cy + r)
    aw = max(2, s // 10)
    d.arc(bbox, start=180, end=360, fill=_ARC, width=aw)
    if s >= 40:
        r2 = r - aw - max(1, s // 32)
        d.arc((cx - r2, cy - r2, cx + r2, cy + r2),
              start=180, end=360, fill=_ARC_SOFT,
              width=max(1, s // 48))

    # 100% tick at the left end of the gauge (start of the scale)
    tick_w = max(1, s // 30)
    d.line((cx - r + tick_w, cy - tick_w, cx - r + tick_w, cy + tick_w),
           fill=_ARC, width=max(1, s // 36))

    # amber needle at _NEEDLE_FRACTION of the scale (9 o'clock -> 3 o'clock)
    angle = math.radians(180 + 180 * _NEEDLE_FRACTION)
    nx = cx + r * 0.74 * math.cos(angle)
    ny = cy + r * 0.74 * math.sin(angle)
    d.line((cx, cy, nx, ny), fill=_NEEDLE, width=max(2, s // 12))
    d.ellipse((nx - s / 22, ny - s / 22, nx + s / 22, ny + s / 22),
              fill=_NEEDLE)
    d.ellipse((cx - s / 16, cy - s / 16, cx + s / 16, cy + s / 16),
              fill=_PIVOT)
    return img


def make_photoimage(root):
    """tk.PhotoImage for the window icon, or None when unavailable."""
    try:
        from PIL import ImageTk

        return ImageTk.PhotoImage(make_icon_image(64), master=root)
    except Exception as e:  # noqa: BLE001 - icon is cosmetic
        log.debug("window icon unavailable: %s", e)
        return None


def save_ico(path: str, sizes=None) -> None:
    """Write a multi-size .ico for the EXE (used by build_exe.ps1)."""
    sizes = sizes or [(16, 16), (24, 24), (32, 32), (48, 48),
                      (64, 64), (128, 128), (256, 256)]
    make_icon_image(256).save(path, format="ICO", sizes=sizes)
