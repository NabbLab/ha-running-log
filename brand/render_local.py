"""Build HA's local light/dark brand assets and an optional preview; stdlib only."""
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "custom_components/running_log/brand"
NAVY, INK, MINT = (25, 52, 85), (194, 223, 255), (109, 231, 185)
# Original, monoline lettering. Coordinates are local to each six-by-ten glyph.
GLYPHS = {
    "R": [[(0, 10), (0, 0), (4, 0), (6, 2), (6, 3.5), (4, 5), (0, 5)], [(3, 5), (6, 10)]],
    "U": [[(0, 0), (0, 7.5), (1, 9.4), (3, 10), (5, 9.4), (6, 7.5), (6, 0)]],
    "N": [[(0, 10), (0, 0), (6, 10), (6, 0)]],
    "I": [[(0, 0), (3, 0)], [(1.5, 0), (1.5, 10)], [(0, 10), (3, 10)]],
    "G": [[(6, 1.1), (4.7, 0), (1.6, 0), (0, 1.7), (0, 8.3), (1.6, 10), (4.6, 10), (6, 8.6), (6, 5.6), (3.8, 5.6)]],
    "L": [[(0, 0), (0, 10), (5.6, 10)]],
    "O": [[(1.6, 0), (4.4, 0), (6, 1.6), (6, 8.4), (4.4, 10), (1.6, 10), (0, 8.4), (0, 1.6), (1.6, 0)]],
}


def png(width, height, pixels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    stride = width * 4
    rows = b"".join(b"\0" + pixels[i:i + stride] for i in range(0, len(pixels), stride))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


class Canvas:
    def __init__(self, width, height, color=(0, 0, 0, 0)):
        self.w, self.h = width, height
        self.pixels = bytearray(bytes(color) * width * height)

    def paint(self, bounds, color, mask):
        x0, y0, x1, y1 = bounds
        for y in range(max(0, int(y0)), min(self.h, int(y1) + 1)):
            for x in range(max(0, int(x0)), min(self.w, int(x1) + 1)):
                alpha = round(255 * max(0, min(1, mask(x + .5, y + .5) + .5)))
                if not alpha:
                    continue
                i = 4 * (y * self.w + x)
                old = self.pixels[i:i + 4]
                remain = old[3] * (255 - alpha) / 255
                out = alpha + remain
                rgb = [round((a * alpha + b * remain) / out) for a, b in zip(color, old)]
                self.pixels[i:i + 4] = bytes((*rgb, round(out)))

    def circle(self, x, y, radius, color, stroke=0):
        edge = radius + stroke + 1

        def mask(px, py):
            distance = ((px - x) ** 2 + (py - y) ** 2) ** .5
            return stroke - abs(distance - radius) if stroke else radius - distance

        self.paint((x - edge, y - edge, x + edge, y + edge), color, mask)

    def line(self, p, q, radius, color):
        x, y = p
        u, v = q
        dx, dy = u - x, v - y
        edge = radius + 1

        def mask(px, py):
            t = max(0, min(1, ((px - x) * dx + (py - y) * dy) / (dx * dx + dy * dy)))
            return radius - ((px - x - t * dx) ** 2 + (py - y - t * dy) ** 2) ** .5

        self.paint((min(x, u) - edge, min(y, v) - edge, max(x, u) + edge, max(y, v) + edge), color, mask)

    def save(self, path):
        path.write_bytes(png(self.w, self.h, self.pixels))


def track(canvas, x, y, scale, dark):
    canvas.circle(x, y, 115 * scale, NAVY)
    if dark:
        canvas.circle(x, y, 113 * scale, (94, 144, 192), 2 * scale)
    for lane in (61, 77, 93):
        canvas.circle(x, y, lane * scale, INK, 2 * scale)
    canvas.circle(x, y - 93 * scale, 9 * scale, MINT)


def logo(canvas, scale, dark, offset=0):
    track(canvas, 90 * scale, offset + 90 * scale, .65 * scale, dark)
    x, y, size = 189 * scale, offset + 57 * scale, 6.6 * scale
    for glyph in "RUNNING LOG":
        if glyph == " ":
            x += 3.5 * size
            continue
        for path in GLYPHS[glyph]:
            points = [(x + u * size, y + v * size) for u, v in path]
            for p, q in zip(points, points[1:]):
                canvas.line(p, q, .72 * size, INK if dark else NAVY)
        x += (5 if glyph == "I" else 8.2) * size


def main(argv):
    if argv:
        assert len(argv) == 1, "Pass one preview output path"
        preview = Canvas(800, 440, (244, 248, 252, 255))
        row = bytes((16, 24, 36, 255)) * 800
        preview.pixels[800 * 220 * 4:] = row * 220
        logo(preview, 1, False, 20)
        logo(preview, 1, True, 240)
        preview.save(Path(argv[0]))
        return
    OUTPUT.mkdir(exist_ok=True)
    for dark in (False, True):
        for scale in (1, 2):
            prefix, suffix = ("dark_" if dark else ""), ("@2x" if scale == 2 else "")
            icon_path = OUTPUT / f"{prefix}icon{suffix}.png"
            if not dark and scale == 1:
                icon_path.write_bytes((ROOT / "brand/icon.png").read_bytes())
            else:
                icon = Canvas(256 * scale, 256 * scale)
                track(icon, 128 * scale, 128 * scale, scale, dark)
                icon.save(icon_path)
            wordmark = Canvas(760 * scale, 180 * scale)
            logo(wordmark, scale, dark)
            wordmark.save(OUTPUT / f"{prefix}logo{suffix}.png")


if __name__ == "__main__":
    main(sys.argv[1:])
