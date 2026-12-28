"""An old computer: a chunky case that keeps still, and a little face of coarse phosphor pixels on its screen. All in greens.

The ball writes over every film, in pure green (sign.py), and what is pure green itself hides it. The case is seen a little from
above: its top is in full light, so it is pure green, and there the Wi-Fi sign and the name fall; the battery falls on a label that
is folded over the front edge. Everything else stays some pixels away from them. At night the case is dark, and there are three small
lamps in these places (`night_light`).

`Computer(mood).frame(number)` is one picture. What the screen shows is in `Screen`, one method for each mood; how the face moves is
in motion.py. All that moves on the screen does so in whole pixels, as it did then.
"""
import os
from functools import cache

import numpy as np
from PIL import Image, ImageFilter

from motion import FPS, MOODS, STEPS, ease

SIZE = 480
FINE = 2                                            # it is computed that many times larger
ROW, X = (np.mgrid[0:SIZE * FINE, 0:SIZE * FINE].astype(np.float32) + .5) / FINE
RADIUS = np.hypot(X - 240, ROW - 240) / 240
LIFT = 8                                            # the whole computer stands that much higher than the numbers below say, so that the
Y = ROW + LIFT                                      # name stands on the edge of its top. Only what has to do with the signs counts in ROW
GLASS = 127.5, 190, 352.5, 340                        # the screen: left, top, right, bottom
DOT = 5                                             # pixels of the ball for one of its own
COLS, ROWS = 45, 32
R, C = np.mgrid[0:ROWS, 0:COLS].astype(np.float32)
# How bright the case is, and which green that is. Without red and with little blue, so that nothing runs over into the pure green.
LIGHT = np.array([0, .12, .35, .60, .82, 1., 1.4])
CASE = np.array([[0, 0, 0], [0, 24, 12], [0, 78, 32], [0, 146, 44], [0, 212, 34], [0, 255, 0], [150, 255, 150]], float)
GLOW = np.array([0, .15, .45, .8, 1., 1.6])         # and the phosphor
PHOSPHOR = np.array([[1, 12, 7], [2, 44, 24], [14, 138, 70], [70, 232, 120], [150, 255, 170], [232, 255, 228]], float)
BADGE = os.environ.get("BALL_BADGE") or "BALL"       # the word under the screen
BADGE_WIDE = 104                                    # so much room is there for it
BRASS = np.array([214, 255, 214], np.float32)       # the letters on it, and how bright they are at night
FAINT = np.array([.20, .36, .24], np.float32)
DARK = .13                                          # the case at night, where the lamp doesn't reach
NIGHT = .46                                         # the screen at night: people may sleep in that room
SIGNS = np.zeros_like(X)
for box, more in (((136, 113, 165, 135), 6), ((189, 119, 314, 138), 6), ((220, 147, 260, 167), 3)):
    SIGNS = np.maximum(SIGNS, (X > box[0] - more) & (X < box[2] + more) & (ROW > box[1] - 6) & (ROW < box[3] + 2.5))


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def shades(x, stops, colours):
    return np.stack([np.interp(x, stops, colours[:, c]) for c in range(3)], -1).astype(np.float32)


def blur(a, radius):
    """Of values from 0 to 1"""
    small = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    return np.asarray(small.filter(ImageFilter.GaussianBlur(radius)), np.float32) / 255


def away(box, corner, x=X, y=Y):
    """How far outside a box with round corners (negative: inside)"""
    left, top, right, bottom = box
    dx, dy = np.abs(x - (left + right) / 2) - (right - left) / 2 + corner, np.abs(y - (top + bottom) / 2) - (bottom - top) / 2 + corner
    return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - corner


def inside(d):
    return np.clip(.5 - d * FINE / 1.5, 0, 1)


def slope(d, wide):
    """The light on a round edge `wide` pixels across: the lamp is at the upper left."""
    gy, gx = np.gradient(d, 1 / FINE)
    steep = np.clip(1 + d / wide, 0, 1)
    return -(gx * .50 + gy * .72) * steep ** 1.5


# Letters as lines through the points of a grid, named like the keys on the left of a keyboard:
#   q w e
#   a s d
#   z x c        Strokes in capitals have round corners.
STROKES = {
    "A": "ZQEC ad", "B": "qz QEDA ADCZ", "C": "EQZC", "D": "qz QECZ", "E": "eq qz zc ad", "F": "eq qz ad", "G": "EQZCD ds", "H": "qz ec ad",
    "I": "wx", "J": "ECZA", "K": "qz ea ac", "L": "qz zc", "M": "zq qs se ec", "N": "zq qc ce", "O": "WECZQW", "P": "zq QEDA",
    "Q": "WECZQW sc", "R": "zq QEDA sc", "S": "EQADCZ", "T": "qe wx", "U": "QZCE", "V": "qx xe", "W": "qz zs sc ce", "X": "qc ze",
    "Y": "qs es sx", "Z": "qe ez zc", "0": "WECZQW", "1": "qw wx", "2": "QEDAZC", "3": "QECZ ad", "4": "qa ad ec", "5": "eq qa ADCZ",
    "6": "EQZCDA", "7": "qe ex", "8": "WECZQW ad", "9": "DAQECZ", "-": "ad", ".": "xx", " ": "",
}
GRID = {key: (i % 3 - 1, i // 3 - 1) for i, key in enumerate("qweasdzxc")}


def letters(word, x, y, high=21.5, wide=21., thick=5.6, gap=8.5):
    """A word around (x, y), as on the badges of that time. -> how much of each pixel is letter"""
    word = word.upper()
    if not word.strip() or len(word) > 10 or set(word) - set(STROKES):
        raise SystemExit("the badge takes 1 to 10 letters, digits, spaces, - and .")
    narrow = {"I": 0, ".": 0, "1": .5}
    half = [(wide - thick) / 2 * narrow.get(c, 1) for c in word]
    long = sum(2 * h + thick for h in half) + (len(word) - 1) * gap
    k = min(1, BADGE_WIDE / long)                   # a long word is smaller
    at, rows = -long / 2, slice(round((y - LIFT - high) * FINE), round((y - LIFT + high) * FINE))
    here_x, here_y, d = X[rows] - x, Y[rows] - y, np.full_like(X[rows], 99)
    for c, w in zip(word, half):
        at += w + thick / 2
        for stroke in STROKES[c].split():
            points = [np.array(GRID[key]) * (w, (high - thick) / 2) for key in stroke.lower()]
            for px, py in along(points, 5.5 if stroke.isupper() else 0):
                d = np.minimum(d, np.hypot(here_x - k * (at + px), here_y - k * py))
        at += w + thick / 2 + gap
    out = np.zeros_like(X)
    out[rows] = inside(d - k * thick / 2)
    return out


def along(corners, r, step=.4):
    """Points on a line through these corners, which are rounded with radius r"""
    points = [np.array(p, float) for p in corners]
    out = [points[0]]
    for before, here, after in zip(points, points[1:], points[2:]):
        a, b = (before - here) / np.hypot(*(before - here)), (after - here) / np.hypot(*(after - here))
        k = min(r, np.hypot(*(before - here)) / (1 if before is points[0] else 2), np.hypot(*(after - here)) / (1 if after is points[-1] else 2))
        turn = np.linspace(0, np.pi / 2, 12)[:, None]
        out += list(here + (a + b) * k - b * k * np.cos(turn) - a * k * np.sin(turn)) if k else [here]
    out.append(points[-1])
    return [p + (q - p) * f for p, q in zip(out, out[1:]) for f in np.arange(0, 1, step / max(np.hypot(*(q - p)), step))] + out[-1:]


class Case:
    """All that keeps still: `picture` (0 to 255), and `glass`: how much of each pixel is screen"""

    def __init__(self):
        light = np.zeros_like(X)
        # behind it: a soft light on the wall, and the desk
        wall = .16 * np.exp(-(np.hypot((X - 240) / 230, (Y - 235) / 190)) ** 4) + .05
        desk = smooth((Y - 384) / 6)
        light = wall * (1 - desk) + desk * (.30 - .16 * smooth((Y - 390) / 60))
        light *= 1 - .75 * np.exp(-(np.maximum(away((78, 372, 406, 392), 6), 0) / 13) ** 2)          # its shadow
        # the top, seen from above: narrower at the back
        back, front = 82, 150
        t = np.clip((Y - back) / (front - back), 0, 1)
        half = 154 + 20 * t
        d = np.maximum(np.abs(X - 240) - half, back - Y)
        d = np.maximum(d, (back + 9 - Y) * .7 + (np.abs(X - 240) - half + 9) * .7 - 4)            # round corners at the back
        top = 1.02 - .42 * smooth((np.abs(X - 240) - 100) / 74) * np.where(X < 240, .70, 1.1) - .30 * smooth((101 - Y) / 14)
        top = np.minimum(top, 1)
        for k in range(-10, 11):                                                                    # vents
            x = 240 + k * 12.5 * (.90 + .10 * (Y - back) / 20)
            top *= 1 - .80 * inside(away((-2.6, 87.5, 2.6, 99.5), 2.4, X - x))
        a = inside(d) * (Y < front + 3)
        light = light * (1 - a) + a * top
        # the front
        box = (66, 148, 414, 386)
        d = away(box, 20)
        d = np.where(Y < 200, np.maximum(np.abs(X - 240) - 174, 148 - Y), d)
        face = .58 - .12 * smooth((Y - 200) / 180) - .07 * (X - 240) / 174
        face += .30 * slope(d, 9) * smooth((Y - 152) / 14) + .45 * np.exp(-np.maximum(Y - 149.5, 0) / 3.2)         # the edge towards the top shines
        # the frame of the screen: it leads inwards
        l, u, r, b = GLASS
        hole = away((l - 15, u - 7, r + 15, b + 8), 26)
        frame = .40 - .52 * slope(hole, 26)
        frame *= 1 - .35 * smooth((-away((l - 3, u - 3, r + 3, b + 3), 20)) / 3)
        h = inside(hole)
        rim = np.exp(-((hole + .5) / 1.6) ** 2)
        gy, gx = np.gradient(hole, 1 / FINE)
        face = face * (1 - h) + frame * h + rim * (.20 * (gx * .5 + gy * .7))
        # below the screen: the badge, two knobs, the power light
        middle, knobs, self.lamp = 240, (112, 140), (364., 366.)
        plate = away((middle - 60, 351.5, middle + 60, 380.5), 5)
        face *= 1 - .45 * np.exp(-(np.maximum(plate, 0) / 2) ** 2)
        face += .30 * np.exp(-((plate - 1.2) / .9) ** 2) * np.where(Y - 366 + (X - middle) * .2 > 0, 1, -.3)     # it is let in: its lower edge shines
        face = face * (1 - inside(plate)) + inside(plate) * .10
        self.badge = letters(BADGE, middle, 366)[..., None]
        for x in knobs:
            d_ = np.hypot(X - x, Y - 366) - 9
            face *= 1 - .45 * np.exp(-(np.maximum(np.hypot(X - x - 1.5, Y - 368) - 9, 0) / 2.5) ** 2)
            face = face * (1 - inside(d_)) + inside(d_) * (.66 + .55 * slope(d_, 6))
            mark = away((-1.2, -8, 1.2, -1.5), .8, (X - x) * .8 + (Y - 366) * .6, (Y - 366) * .8 - (X - x) * .6)
            face *= 1 - .75 * inside(mark)
        d_ = np.hypot(X - self.lamp[0], Y - self.lamp[1]) - 6.5
        face *= 1 - .55 * inside(d_)
        grain = np.random.default_rng(8).normal(0, 1, (SIZE, SIZE)).repeat(FINE, 0).repeat(FINE, 1)
        face = face * (1 + .014 * grain)            # plastic
        a = inside(d) * (Y > 148)
        light = light * (1 - a) + a * face
        # the keyboard, seen from above too
        t = np.clip((Y - 398) / 44, 0, 1)
        half = 112 + 22 * t
        d = np.maximum(np.maximum(np.abs(X - 240) - half, 398 - Y), Y - 445)
        light *= 1 - .6 * np.exp(-(np.maximum(d, 0) / 5) ** 2) * (Y > 388)
        a = inside(d)
        light = light * (1 - a) + a * (.50 + .22 * np.exp(-((Y - 399) / 1.6) ** 2))
        self.keys = []
        for row in range(4):
            y0 = 402.5 + row * 9.6 + row * row * .25
            y1 = y0 + 7.4 + .3 * row
            wide = 104 + 20 * (y0 - 398) / 44
            many = 13 - row if row < 3 else 3
            cuts = np.linspace(-wide, wide, many + 1) if row < 3 else np.array([-wide, -wide * .56, wide * .56, wide])
            for p, q in zip(cuts, cuts[1:]):
                key = away((240 + p + 1.1, y0, 240 + q - 1.1, y1), 2)
                light = light * (1 - .72 * inside(key - 1.1)) + .72 * inside(key - 1.1) * .16
                a = inside(key)
                light = light * (1 - a) + a * (.74 + .30 * slope(key, 2.5) - .05 * row)
                self.keys.append((240 + (p + q) / 2, (y0 + y1) / 2, (q - p) / 2, (y1 - y0) / 2))
        self.bare = shades(light, LIGHT, CASE)      # for the night, which has lamps in these places
        # the label over the edge, and nothing but pure green where the ball writes
        label = away((213, 120, 267, 170.5), 7, y=ROW)
        light *= 1 - .45 * np.exp(-(np.maximum(away((215, 143, 269, 172.5), 7, y=ROW), 0) / 2.2) ** 2) * (ROW > 142) * (1 - inside(label))
        light = np.where(inside(label) > 0, light * (1 - inside(label)) + inside(label), light)
        light = np.maximum(light, SIGNS)
        self.picture = shades(light, LIGHT, CASE)
        x, y = (X - (l + r) / 2) / ((r - l) / 2), (Y - (u + b) / 2) / ((b - u) / 2)
        self.glass = inside(away((l, u, r, b), 24) + 3 * (np.abs(x * y)) ** 2)
        # the glass bulges, so what is on it does too
        bulge = 1 + .035 * (x ** 2 + y ** 2)
        self.at = (y * bulge * .97 + 1) / 2 * ROWS, (x * bulge * .97 + 1) / 2 * COLS
        self.dark = np.clip(1.12 - .42 * (x ** 2 + y ** 2) ** 1.3, .25, 1)
        # a window in the glass
        w = inside(away((-.80, -.86, -.16, -.34), .1, x + .30 * y + .06 * x * x, y - .06 * x) * 40)
        self.window = blur(w * (1 - .8 * inside((np.abs(x + .30 * y + .48) - .02) * 40)), 3) * smooth((.1 - y) * 1.3) * .10
        self.window += .10 * np.exp(-((away((l + 6, u + 6, r - 6, b - 6), 20) + 1) / 2.2) ** 2) * smooth((-x - y - .5))
        row, col = self.at
        a, b_ = row - np.floor(row) - .5, col - np.floor(col) - .5
        self.dot = np.clip(1.25 - (np.abs(a) / .47) ** 5, .30, 1) * np.clip(1.25 - (np.abs(b_) / .52) ** 6, .55, 1)     # lines, and a hint of columns
        self.lines = .5 + .5 * np.cos(2 * np.pi * row)


case = cache(Case)


@cache
def night_light():
    """At night the case is dark, and only three small lamps are on, no larger than the ball's own signs need: a button for the Wi-Fi,
    a plate for the name, and a label for the battery. -> how much of each pixel is lamp, and how much of its light falls on the case"""
    d = np.minimum.reduce([away(box, corner, y=ROW) for box, corner in (
        ((132.5, 109.5, 168.5, 141), 6), ((185.5, 109.5, 317.5, 141), 6), ((216.5, 144, 263.5, 170), 8))])
    out = np.maximum(d - 1.5, 0)                    # first a thin dark rim
    light = (.62 * np.exp(-out / 7) + .38 * np.exp(-out / 30)) * (1 - .75 * np.exp(-(np.maximum(d - .6, 0) / 1.1) ** 2))
    return inside(d)[..., None], light[..., None]


LETTERS = {
    "?": ("..####..", ".######.", "##....##", "##....##", ".....##.", "....##..", "...##...", "...##...", "........", "...##...", "...##..."),
    "!": ("##", "##", "##", "##", "##", "##", "..", "##", "##"),
    "z": ("####", "..#.", ".#..", "####"),
    "Z": ("######", "....#.", "...#..", "..#...", ".#....", "######"),
    ">": ("#..", ".#.", "..#", ".#.", "#.."),
    "v": (".........#", "........##", ".......##.", "#.....##..", "##...##...", ".##.##....", "..###.....", "...#......"),
}


class Screen:
    """What the screen shows at one moment: a brightness for each of its own pixels. x and y count from its middle."""

    def __init__(self, mood, number):
        self.mood, self.t, self.T = mood, number / FPS, mood.seconds
        self.on = np.zeros((ROWS, COLS), np.float32)
        self.yaw, self.pitch = mood.track("yaw", self.t), mood.track("pitch", self.t)     # where it looks: right and down
        self.voice = mood.voice(number * STEPS)
        self.lid = mood.track("lid", self.t, 1.0)   # 1: open
        self.x, self.y = C - 22, R - 15
        self.jolt = 0                               # how far the rows are out of place
        self.power = 1.0
        getattr(self, mood.name)()

    def put(self, where, light=1.0):
        self.on = np.where(where, np.maximum(self.on, light), self.on)

    def rub(self, where):
        self.on = np.where(where, 0, self.on)

    def letter(self, sign, x, y, light=1.0, large=1):
        rows = np.array([[c == "#" for c in row] for row in LETTERS[sign]]).repeat(large, 0).repeat(large, 1)
        top, left = round(y) + 15, round(x) + 22
        for i, j in zip(*rows.nonzero()):
            if 0 <= top + i < ROWS and 0 <= left + j < COLS:
                self.on[top + i, left + j] = max(self.on[top + i, left + j], light)

    # ---- the parts of the face; (x, y) is its middle, between eyes and mouth
    def eye(self, x, y, lid=1.0, wide=5, high=8):
        """A block without corners; the lid comes down over it"""
        dx, dy = np.abs(self.x - round(x)), self.y - round(y)
        tall = max(round(high * lid), 1)
        if tall <= 2:
            return self.put((dx <= wide // 2 + 1) & (dy >= 1) & (dy <= 2))
        low = high // 2
        body = (dx <= wide // 2) & (dy <= low) & (dy > low - tall)
        corner = (dx == wide // 2) & ((dy == low) | (dy == low - tall + 1))
        self.put(body & ~corner)

    def glad(self, x, y):
        """An eye that laughs: a roof"""
        dx, dy = np.abs(self.x - round(x)), self.y - round(y)
        self.put((dx <= 4) & (dy >= dx - 3) & (dy <= dx - 1))

    def shut(self, x, y):
        """An eye that sleeps: a bowl"""
        dx, dy = np.abs(self.x - round(x)), self.y - round(y)
        self.put((dx <= 4) & (dy == 3 - np.floor(dx ** 2 / 7)) | (dx <= 2) & (dy == 2))

    def brow(self, x, y, lean=0.0, half=3):
        """`lean`: how much higher its right end is"""
        dx, dy = self.x - round(x), self.y - round(y)
        rise = np.round(lean * dx / half)
        self.put((np.abs(dx) <= half) & (dy + rise >= 0) & (dy + rise <= 1))

    def mouth(self, x, y, half=8, bend=3.0, opening=0.0, teeth=False):
        """A line two pixels thick; `bend` > 0 smiles. Open, it is a bowl"""
        u = (self.x - round(x)) / half
        arch = np.clip(1 - u ** 2, 0, 1)
        dy, there = self.y - round(y), np.abs(u) <= 1.01
        line = np.round(bend * (arch - .5))
        if opening < .8:
            return self.put(there & (dy - line >= 0) & (dy - line <= 1))
        low = np.round(line + opening * np.sqrt(arch)) + 1
        self.put(there & (dy >= line) & (dy <= low), 1.0)
        self.rub(there & (np.abs(u) < 1 - 1.4 / half) & (dy > line) & (dy < low))
        if teeth:
            self.put(there & (np.abs(u) < 1 - 1.4 / half) & (dy > line) & (dy <= line + max(1, round(opening * .34))) & (dy < low), .62)

    def pair(self, x, y, apart=8, **more):
        """Both eyes, further to where it looks than the face goes"""
        a, b = np.clip(6.5 * self.yaw, -3, 3), np.clip(5.5 * self.pitch, -2.4, 2.4)
        for side in (-1, 1):
            self.eye(x + side * apart + a, y + b, self.lid, **more)

    def middle(self, much=3.0):
        return np.clip(much * self.yaw, -2, 2), np.clip(much * self.pitch, -1.5, 1.5)

    # ---- what it does
    def idle(self):
        """Looks around, blinks, breaks into a smile. The cursor waits"""
        x, y = self.middle()
        broad = float(ease((self.t - .45 * self.T) / .5) * (1 - ease((self.t - .82 * self.T) / .5)))
        self.lid = np.clip(self.lid * 1.4, 0, 1)
        self.pair(x, y - 4)
        self.mouth(x, y + 7 - broad, 7 + 2 * broad, 2.6 + 1.6 * broad, 4.4 * broad if broad > .3 else 0, teeth=True)
        self.letter(">", -20, 11, .55)
        if self.t % 1 < .55:
            self.put((np.abs(self.x + 14) <= 1) & (self.y >= 11) & (self.y <= 15), .7)

    def listening(self):
        """Wide eyes, brows up, and the sound that comes in"""
        self.pair(0, -6, high=9, wide=7)
        for side in (-1, 1):
            self.brow(side * 8, -14)
        self.mouth(0, 3, 3, 1.6)
        k = np.round((self.x + 21) / 3)                                 # columns, two wide
        a = 2 * np.pi * self.t / self.T
        high = 1 + 8.5 * np.abs(np.sin(3 * a + k * 1.9) * np.sin(5 * a + k * .73 + 1)) * np.exp(-((k - 7) / 7) ** 4)
        self.put((self.x + 21 - 3 * k <= 0) & (self.y > 15 - np.round(high)) & (self.y <= 15) & (k >= 0) & (k <= 14), .75)

    def thinking(self):
        """Looks up and aside, one brow higher; a thought rises, dot by dot"""
        self.pair(-9, -2)
        self.brow(-15, -10)
        self.brow(1, -11 - (self.pitch < -.42), 1)
        self.mouth(-6, 8, 4, 0)
        many = int(self.t / self.T * 8) % 4
        for x, y, r in ((8, 1, 1), (12, -5, 2), (17, -11, 3))[:many]:
            self.put((np.abs(self.x - x) <= r) & (np.abs(self.y - y) <= r) & (np.abs(self.x - x) + np.abs(self.y - y) <= 2 * r - (r > 1)))

    def speaking(self):
        """The mouth follows the voice, and it goes out to both sides"""
        x, y = self.middle(4)
        self.pair(x, y - 4)
        self.mouth(x, y + 5, 7 - self.voice, 2.4, 5.4 * self.voice, teeth=True)
        for k, delay in enumerate((.0, .10, .20)):
            loud = self.mood.voice(round((self.t - delay) * FPS * STEPS))
            if loud > .30:
                r = np.hypot((self.x - x), (self.y - y - 5) * 1.0)
                self.put((np.abs(r - 13.5 - 3.2 * k) < .55) & (np.abs(self.y - y - 5) < 3.4 + 1.6 * k), .75 - .15 * k)

    def working(self):
        """It writes programs: the lines run up beside the face, and it reads along"""
        n = 12                                      # so many lines, then they begin again
        step = self.t / self.T * n
        whole, part = int(step), step % 1
        for k in range(8):
            line = (whole - k) % n
            r = np.random.default_rng(100 + line)
            indent, words = int(r.integers(0, 3)) * 2, r.integers(2, 6, 4)
            row, at, end = 12 - 4 * k, 2 + indent, 2 + indent + 17 * (min(1, part * 1.25) if k == 0 else 1)
            for i, w in enumerate(words):
                here = (self.x >= at) & (self.x < min(at + w, end, 21.4)) & (self.y >= row) & (self.y <= row + 1)
                self.put(here, .95 if k == 0 else .62 if i else .80)
                at += w + 1
            if k == 0:
                at = min(max(end, 2 + indent), 20)
                self.put((self.x >= at) & (self.x < at + 2) & (self.y > row - 2) & (self.y <= row + 1))
        self.yaw = .22 + .24 * (part - .5)
        self.pitch = .28
        self.pair(-12, -4, apart=5.5, wide=5, high=7)
        for side in (-1, 1):
            self.brow(-12 + side * 5.5 + 1, -11, -side * 1.0, 2)
        self.mouth(-11, 6, 4, 1.4)

    def done(self):
        """Laughs, with all its teeth, and hops; sparks"""
        hop = round(2.2 * abs(np.sin(2 * np.pi * self.t / self.T * 2)))
        for side in (-1, 1):
            self.glad(side * 9, -5 - hop)
        self.mouth(0, 6 - hop, 10, 5.0, 5.6, teeth=True)
        rng = np.random.default_rng(3)
        for k in range(12):
            side, at, start = 1 if k % 2 else -1, rng.uniform(15.5, 21), rng.uniform(0, 1)
            age = (self.t / self.T * 2 + start) % 1
            x, y = np.round(side * at), np.round(13 - 28 * age)
            large = .6 if k % 3 else 1.1
            self.put((np.abs(self.x - x) + np.abs(self.y - y) <= large) & (age < .92), .9 - .5 * age)

    def question(self):
        """It needs somebody: brows up, and a large question mark that blinks"""
        self.yaw, self.pitch = 0, -.1
        self.pair(-9, -4, apart=7, high=9)
        for side in (-1, 1):
            self.brow(-9 + side * 7, -12 - (side > 0))
        self.mouth(-9, 7, 4, 0, 2.2)
        if self.t % 1.0 < .66:
            self.letter("?", 5, -12, 1.0, 2)

    def trouble(self):
        """Something went wrong: worried, and the picture is not quite right"""
        x, y = self.middle(3)
        self.pair(x - 4, y - 2, high=7)
        for side in (-1, 1):
            self.brow(x - 4 + side * 8, y - 9, -side * 1.6)
        self.mouth(x - 4, y + 9, 6, -3.4)
        if self.t % 1.0 < .6:
            self.letter("!", 15, -9, 1.0, 2)
        a = self.t / self.T
        for at, how in ((.22, 3), (.25, -2), (.62, 2), (.645, -4), (.67, 2)):
            if 0 <= a - at < .02:
                band = np.abs(R - (5 + 40 * (a * 7 % 1) * .6)) < 5
                self.jolt = np.where(band[:, 0], how, 0)
                self.power = .72

    def asleep(self):
        breath = .5 - .5 * np.cos(2 * np.pi * self.t / self.T)
        y = round(1.2 * breath)
        for side in (-1, 1):
            self.shut(-6 + side * 8, y - 2)
        self.mouth(-6, y + 8, 2, 0)
        for k in range(2):
            age = (self.t / self.T + k / 2) % 1
            light = float(np.clip(age * 5, 0, 1) * np.clip((1 - age) * 3, 0, 1))
            if light > .12:
                self.letter("zZ"[age > .45], 8 + 7 * age, 1 - 15 * age, light)
        self.power = .85 + .15 * breath


class Computer:
    def __init__(self, name):
        self.mood = MOODS[name]
        self.seconds, self.asleep = self.mood.seconds, name == "asleep"
        self.frames = round(self.seconds * FPS)

    def screen(self, number):
        s = Screen(self.mood, number % self.frames)
        on = s.on * s.power
        if np.ndim(s.jolt):
            on = np.stack([np.roll(row, k) for row, k in zip(on, s.jolt)])
        return on

    def frame(self, number):
        """-> 480 x 480 x 3 bytes; after the last one comes the first"""
        c, many = case(), self.frames
        number %= many
        on = self.screen(number)
        for back, left in ((1, .42), (2, .18)):                         # the phosphor goes on glowing for a moment
            on = np.maximum(on, left * self.screen((number - back) % many))
        row, col = (np.clip(v, 0, m - 1).astype(int) for v, m in zip(c.at, (ROWS, COLS)))
        light = on[row, col] * ((c.at[0] >= 0) & (c.at[1] >= 0) & (c.at[0] < ROWS) & (c.at[1] < COLS))
        near, wide = blur(light, 4 * FINE), blur(light * .9, 14 * FINE)
        t = number / many
        roll = np.exp(-(((Y - GLASS[1]) / 160 - (t * 2) % 1.3 + .15) / .07) ** 2) * np.sin(np.pi * ((t * 2) % 1)) ** .5
        screen = 1.18 * light * c.dot + .50 * near + .42 * wide + (.055 + .022 * roll) * (.65 + .35 * c.lines)
        screen = shades(screen * c.dark + c.window, GLOW, PHOSPHOR)
        picture = (c.bare if self.asleep else c.picture) * (1 - c.glass[..., None]) + screen * c.glass[..., None]
        # its light falls on the frame, the lower edge and the keys
        spill = wide.mean() * 2.2
        around = np.exp(-(np.maximum(away(GLASS, 24), 0) / 9) ** 2) * (1 - c.glass) * (Y > 180)
        lit = blur(np.maximum(light, 0) * c.glass, 22 * FINE)
        picture = picture + (around * (.10 + 2.2 * lit) * (.6 + spill))[..., None] * np.array([10, 120, 50], np.float32)
        picture = picture * (1 - c.badge) + BRASS * c.badge
        picture = picture + self._lamp(number, c)
        if self.mood.name == "working":
            picture = picture + self._keys(number, c)
        picture = np.clip(picture, 0, 255) * np.clip((1.0 - RADIUS) / .02, 0, 1)[..., None]
        if self.asleep:
            lamp, light = night_light()             # it falls on the case; the screen has its own
            light = np.maximum(light, DARK) * (1 - c.badge) + FAINT * c.badge
            picture = picture * (light * (1 - c.glass[..., None]) + NIGHT * c.glass[..., None])
            picture = picture * (1 - lamp) + lamp * CASE[5]
        small = picture.reshape(SIZE, FINE, SIZE, FINE, 3).mean((1, 3))
        return np.clip(small + .5, 0, 255).astype(np.uint8)

    def _lamp(self, number, c):
        """The power light. In trouble it blinks."""
        t = number / FPS
        on = {"asleep": .45 + .55 * (.5 - .5 * np.cos(2 * np.pi * t / self.seconds)), "trouble": float(t % .5 < .28)}.get(self.mood.name, 1.0)
        x, y = c.lamp
        d = np.hypot(X - x, Y - y)
        out = (inside(d - 4.4) * (1.1 - .5 * np.clip(np.hypot(X - x + 1.4, Y - y + 1.4) / 5, 0, 1)))[..., None] * np.array([190, 235, 190]) * on
        return (out + (np.exp(-(d / 9) ** 2) * .5 * on)[..., None] * np.array([20, 150, 60])).astype(np.float32)

    def _keys(self, number, c):
        """The keys that are being pressed"""
        beat = number * 8 // FPS
        r = np.random.default_rng(900 + beat)
        out = np.zeros_like(X)
        for k in r.choice(len(c.keys) - 3, 2, replace=False):
            x, y, w, h = c.keys[k]
            out = np.maximum(out, inside(away((x - w + 1.1, y - h, x + w - 1.1, y + h), 2)))
        return out[..., None] * np.array([90, 90, 70], np.float32)
