"""Smooth shapes in plain Python: filled row by row at three times the size, ffmpeg shrinks them.

Coordinates are those of the ball's screen: 480 x 480, the middle is (240, 240).
"""
import math

SIZE, SCALE = 480, 3
BIG = SIZE * SCALE


class Picture:
    """One frame of palette indexes. Colours are '#rrggbb'."""

    def __init__(self, background):
        self.colours = []
        self.pix = bytearray([self._index(background)]) * (BIG * BIG)

    def _index(self, colour):
        rgb = bytes.fromhex(colour.lstrip("#"))
        if rgb not in self.colours:
            self.colours.append(rgb)
        return self.colours.index(rgb)

    def _span(self, y, x0, x1, ink):
        a, b = max(0, math.ceil(x0 - .5)), min(BIG, math.ceil(x1 - .5))
        if b > a:
            self.pix[y * BIG + a:y * BIG + b] = ink * (b - a)

    def ellipse(self, cx, cy, rx, ry, colour):
        self.superellipse(cx, cy, rx, ry, 2, colour)

    def circle(self, cx, cy, r, colour):
        self.superellipse(cx, cy, r, r, 2, colour)

    def superellipse(self, cx, cy, rx, ry, power, colour, top=-1.0, bottom=1.0):
        """power 2 is an ellipse, more is squarer; top and bottom cut it off (-1 to 1)."""
        if rx <= 0 or ry <= 0:
            return
        ink = bytes([self._index(colour)])
        cx, cy, rx, ry = cx * SCALE, cy * SCALE, rx * SCALE, ry * SCALE
        for y in range(max(0, int(cy + top * ry)), min(BIG, int(cy + bottom * ry) + 1)):
            t = abs(y + .5 - cy) / ry
            if t < 1 and top <= (y + .5 - cy) / ry <= bottom:
                half = rx * (1 - t ** power) ** (1 / power)
                self._span(y, cx - half, cx + half, ink)

    def ring(self, cx, cy, r, width, colour, inside):
        self.circle(cx, cy, r + width / 2, colour)
        self.circle(cx, cy, r - width / 2, inside)

    def polygon(self, points, colour):
        ink = bytes([self._index(colour)])
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        ys = [y for _, y in pts]
        for y in range(max(0, int(min(ys))), min(BIG, int(max(ys)) + 1)):
            c = y + .5
            xs = sorted(x0 + (c - y0) * (x1 - x0) / (y1 - y0)
                        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]) if (y0 <= c) != (y1 <= c))
            for a, b in zip(xs[::2], xs[1::2]):
                self._span(y, a, b, ink)

    def stroke(self, points, width, colour):
        """A line with round ends and round corners."""
        h = width / 2
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            d = math.hypot(x1 - x0, y1 - y0)
            if d:
                nx, ny = (y0 - y1) / d * h, (x1 - x0) / d * h
                self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], colour)
        for x, y in points:
            self.circle(x, y, h, colour)

    def raw(self):
        """rgb24 is three times as much for the pipe, so: indexes, then the palette (ffmpeg's pal8)."""
        table = b"".join(bytes((b, g, r, 255)) for r, g, b in self.colours)
        return bytes(self.pix) + table.ljust(1024, b"\0")


def arc(cx, cy, rx, ry, start, stop, steps=24):
    """Points along an ellipse; degrees, 0 is right, 90 is down."""
    out = []
    for i in range(steps + 1):
        a = math.radians(start + (stop - start) * i / steps)
        out.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return out
