"""Draw the AQUA SURE app icons (the logo drop on a Deep Ocean tile) as PNG files.

The shapes are the ones in templates/website/_logo_mark.html, in the same 40 x 40 units. No
third-party packages are needed: a small supersampling rasteriser fills the shapes and zlib writes
the PNG. Run from the repository root:

    python source/build_app_icons.py

Files written to aquasure/static/img/:
    icon-192.png, icon-512.png       rounded tile on a transparent background (any-purpose icons)
    icon-maskable-512.png            full square, so Android can crop it to any shape
    apple-touch-icon.png (180 px)    full square, because iPhones fill transparent corners with black
"""

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "aquasure" / "static" / "img"

TILE = (0x06, 0x3B, 0x5C)  # Deep Ocean
DROP = (0x54, 0xC8, 0xE8)  # Crystal Cyan
WHITE = (0xFF, 0xFF, 0xFF)

UNITS = 40.0
TILE_RADIUS = 12.0
# The small highlight on the drop: an arc of radius 5 around (20, 23.6), drawn 1.8 units wide.
HL_CENTRE = (20.0, 23.6)
HL_RADIUS = 5.0
HL_HALF_WIDTH = 0.9
HL_START = math.radians(2.3)
HL_END = math.radians(73.7)


def bezier(p0, p1, p2, p3, steps=32):
    points = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        points.append(
            (
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
            )
        )
    return points


def drop_outline():
    """The drop: a point at the top, a round bottom (radius 9 around (20, 23.5))."""
    points = [(20.0, 7.0)]
    points += bezier((20, 7), (20, 7), (11, 16.5), (11, 23.5))
    steps = 64
    for i in range(1, steps):
        angle = math.pi - math.pi * i / steps  # left, through the bottom, to the right
        points.append((20 + 9 * math.cos(angle), 23.5 + 9 * math.sin(angle)))
    points += bezier((29, 23.5), (29, 16.5), (20, 7), (20, 7))
    return points


def crossings(edges, y):
    """x positions where the horizontal line at y crosses the outline, sorted."""
    xs = []
    for (x0, y0), (x1, y1) in edges:
        if (y0 <= y < y1) or (y1 <= y < y0):
            xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    xs.sort()
    return list(zip(xs[0::2], xs[1::2]))


def in_highlight(x, y):
    dx, dy = x - HL_CENTRE[0], y - HL_CENTRE[1]
    angle = math.atan2(dy, dx)
    if HL_START <= angle <= HL_END:
        return abs(math.hypot(dx, dy) - HL_RADIUS) <= HL_HALF_WIDTH
    for end in (HL_START, HL_END):  # the rounded ends of the stroke
        ex = HL_CENTRE[0] + HL_RADIUS * math.cos(end)
        ey = HL_CENTRE[1] + HL_RADIUS * math.sin(end)
        if math.hypot(x - ex, y - ey) <= HL_HALF_WIDTH:
            return True
    return False


def in_tile(x, y):
    dx = max(TILE_RADIUS - x, x - (UNITS - TILE_RADIUS), 0.0)
    dy = max(TILE_RADIUS - y, y - (UNITS - TILE_RADIUS), 0.0)
    return dx * dx + dy * dy <= TILE_RADIUS * TILE_RADIUS


def render(size, samples, rounded):
    outline = drop_outline()
    edges = list(zip(outline, outline[1:] + outline[:1]))
    step = UNITS / size
    sub = step / samples
    rows = []
    for py in range(size):
        covered = [0] * size
        sums = [[0, 0, 0] for _ in range(size)]
        for sy in range(samples):
            y = py * step + (sy + 0.5) * sub
            spans = crossings(edges, y)
            for px in range(size):
                for sx in range(samples):
                    x = px * step + (sx + 0.5) * sub
                    if rounded and not in_tile(x, y):
                        continue
                    colour = TILE
                    for left, right in spans:
                        if left <= x <= right:
                            colour = WHITE if in_highlight(x, y) else DROP
                            break
                    covered[px] += 1
                    total = sums[px]
                    total[0] += colour[0]
                    total[1] += colour[1]
                    total[2] += colour[2]
        row = bytearray([0])  # PNG filter type 0
        for px in range(size):
            n = covered[px]
            if n == 0:
                row += bytes((0, 0, 0, 0))
            else:
                total = sums[px]
                alpha = round(255 * n / (samples * samples))
                row += bytes((round(total[0] / n), round(total[1] / n), round(total[2] / n), alpha))
        rows.append(bytes(row))
    return b"".join(rows)


def png_bytes(size, raw):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    icons = (
        ("icon-192.png", 192, 4, True),
        ("icon-512.png", 512, 3, True),
        ("icon-maskable-512.png", 512, 3, False),
        ("apple-touch-icon.png", 180, 4, False),
    )
    for name, size, samples, rounded in icons:
        (OUT / name).write_bytes(png_bytes(size, render(size, samples, rounded)))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
