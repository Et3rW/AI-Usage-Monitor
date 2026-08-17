"""Generate tools/icon.ico for the desktop app (multi-size ICO).

Run:  python tools/make_icon.py
Requires: Pillow (available in the build venv).

Draws a dark rounded "monitor card" with a usage-bar chart, matching the
monitoring dashboard identity.
"""

from PIL import Image, ImageDraw

SIZE = 256


def draw(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / SIZE  # scale for sub-sizes
    r = int(56 * s)
    d.rounded_rectangle([8 * s, 8 * s, (SIZE - 8) * s, (SIZE - 8) * s],
                        radius=r, fill=(23, 30, 45, 255))
    # monitor screen
    d.rounded_rectangle([52 * s, 56 * s, 204 * s, 152 * s],
                        radius=int(12 * s), fill=(235, 240, 250, 255))
    # stand
    d.rounded_rectangle([118 * s, 152 * s, 138 * s, 178 * s],
                        radius=int(4 * s), fill=(235, 240, 250, 255))
    d.rounded_rectangle([84 * s, 176 * s, 172 * s, 190 * s],
                        radius=int(5 * s), fill=(235, 240, 250, 255))
    # usage bars: (x0, y0, x1, y1)
    bars = [
        (70, 88, 84, 140, (16, 185, 129)),
        (100, 108, 114, 140, (34, 197, 94)),
        (130, 78, 144, 140, (56, 189, 248)),
        (160, 96, 174, 140, (99, 102, 241)),
    ]
    for x0, y0, x1, y1, c in bars:
        d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s],
                            radius=int(6 * s), fill=c)
    return img


def main() -> None:
    img = draw(SIZE)
    img.save("tools/icon.ico", format="ICO",
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                    (64, 64), (128, 128), (256, 256)])
    print("tools/icon.ico written")


if __name__ == "__main__":
    main()
