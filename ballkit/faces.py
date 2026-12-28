"""A simple face, and the clock. Every loop ends where it began."""
import math
import time

from .draw import Picture, arc

FPS, SECONDS = 24, 4
FRAMES = FPS * SECONDS
CREAM, BLUSH = "#fff3dc", "#ff8a73"
STATES = ("calm", "listening", "speaking")
# one colour per state, so that a glance across the room is enough
GROUND = {"calm": "#17305c", "listening": "#0b5a55", "speaking": "#6b2a63"}
DARK = {"calm": "#0f2145", "listening": "#083f3c", "speaking": "#4b1c46"}


def _wave(t, times=1, shift=0.0):
    return math.sin(2 * math.pi * (times * t + shift))


def _blink(t, at, length=0.045):
    """1 = open, 0 = shut, around the moment `at` of the loop."""
    d = abs(t - at) / length
    return 1.0 if d >= 1 else d * d * (3 - 2 * d)


# How far the mouth opens while speaking: syllables of uneven size, with a pause, closed at both ends.
SYLLABLES = [.0, .75, .35, 1., .45, .8, .2, .6, .95, .4, .0, .0, .55, .9, .3, .7, 1., .5, .85, .25, .6, .1, .0]


def _mouth(t):
    x = t * (len(SYLLABLES) - 1)
    i = min(int(x), len(SYLLABLES) - 2)
    f = x - i
    f = f * f * (3 - 2 * f)
    return SYLLABLES[i] * (1 - f) + SYLLABLES[i + 1] * f


def face(state, t):
    """One frame; t runs from 0 to 1 through the loop."""
    ground, dark = GROUND[state], DARK[state]
    p = Picture(ground)
    p.ring(240, 240, 232, 16, dark, ground)
    dy = 4 * _wave(t)                       # breathing
    if state == "calm":
        lid = min(_blink(t, .30), _blink(t, .82))
        look, eye_h, eye_w = 6 * _wave(t, 1, .1), 46, 34
    elif state == "listening":
        lid = _blink(t, .55)
        look, eye_h, eye_w = 0, 58, 40
        dy = -8 + 3 * _wave(t)
        for k in range(2):                  # rings that run inwards: something is coming in
            u = (t * 2 + k / 2) % 1
            p.ring(240, 240, 232 - 34 * u, 9 * math.sin(math.pi * u) + .01, "#5fe3cf", ground)
        p.circle(240, 240, 194, ground)
    else:
        lid = min(_blink(t, .47), _blink(t, .97, .02) if t > .9 else 1)
        look, eye_h, eye_w = 5 * _wave(t, 1), 44, 36
        dy = 3 * _wave(t, 2)
    for side in (-1, 1):
        x, y = 240 + side * 78 + look, 196 + dy
        p.superellipse(x, y, eye_w, max(5.0, eye_h * lid), 2.4, CREAM)
        if lid > .5:                        # pupil and a glint
            up = -8 if state == "listening" else 4
            p.superellipse(x + look * .8, y + up, eye_w * .55, eye_h * .58 * lid, 2.2, dark)
            p.circle(x + look * .8 - 7, y + up - 11, 6.5, CREAM)
        p.ellipse(240 + side * 136 + look * .5, 272 + dy, 27, 16, BLUSH)
        if state == "listening":            # raised brows
            p.stroke(arc(x, y - 58, 36, 20, 215, 325, 12), 11, CREAM)
    my = 306 + dy
    if state == "calm":
        p.stroke(arc(240 + look * .6, my - 34, 58, 46 + 2 * _wave(t), 30, 150), 15, CREAM)
    elif state == "listening":
        p.stroke(arc(240, my - 14, 30, 22, 30, 150, 16), 14, CREAM)
    else:
        o, x = _mouth(t), 240 + look * .6
        if o < .12:
            p.stroke(arc(x, my - 30, 56, 40, 30, 150), 15, CREAM)
        else:                               # a laughing mouth: flat on top, round below
            w, h, y = 62 - 10 * o, 14 + 62 * o, my - 16
            p.superellipse(x, y, w + 9, h + 9, 2.3, CREAM, top=-9 / (h + 9))
            p.superellipse(x, y, w, h, 2.3, dark, top=0)
            if o > .3:                      # tongue, only when the mouth is open
                p.superellipse(x, y + h * .66, w * .56, h * .3, 2.2, BLUSH)
    return p


def face_frames(state):
    for i in range(FRAMES):
        yield face(state, i / FRAMES)


CLOCK_GROUND, CLOCK_DARK, CLOCK_SUN = "#13233f", "#0b1730", "#ffb84d"


def clock(seconds):
    """The dial at `seconds` after midnight, without a second hand: it is a still picture, renewed every minute."""
    p = Picture(CLOCK_DARK)
    p.circle(240, 240, 226, CLOCK_GROUND)
    for k in range(60):
        a = math.radians(k * 6)
        s, c = math.sin(a), -math.cos(a)
        big, quarter = k % 5 == 0, k % 15 == 0
        inner, width = (168, 17) if quarter else (184, 11) if big else (203, 4)
        p.stroke([(240 + s * inner, 240 + c * inner), (240 + s * 207, 240 + c * 207)], width,
                 CREAM if big else "#5d7196")

    def hand(turn, length, width, colour):
        a = 2 * math.pi * turn
        s, c = math.sin(a), -math.cos(a)
        p.stroke([(240, 240), (240 + s * length, 240 + c * length)], width, colour)

    hand(seconds / 43200 % 1, 102, 23, CREAM)
    hand(seconds / 3600 % 1, 162, 15, CREAM)
    p.circle(240, 240, 17, CLOCK_SUN)
    p.circle(240, 240, 6, CLOCK_DARK)
    return p


def now_of_day():
    lt = time.localtime()
    return lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec
