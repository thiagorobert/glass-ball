"""How the face moves in each mood: tracks of (second, value), eased in between. Every loop ends where it began."""
from dataclasses import dataclass, field

import numpy as np

FPS, STEPS = 24, 4                      # STEPS: how often the voice is computed for each picture


def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (6 * x - 15) + 10)


def blink(at, long=.09):
    return [(0, 1.0), (at, 1.0), (at + long, .08), (at + 1.5 * long, .08), (at + 3 * long, 1.0)]


@dataclass
class Mood:
    name: str
    seconds: int
    tracks: dict = field(default_factory=dict)      # "lid" (1: open), "yaw" and "pitch": where it looks, right and down
    syllables: tuple = ()                           # (second, how loud)

    def __post_init__(self):
        t = np.arange(self.seconds * FPS * STEPS) / FPS / STEPS
        self.loud = np.zeros(len(t))
        for at, how in self.syllables:
            since = (t - at) % self.seconds
            self.loud = np.maximum(self.loud, how * np.clip(since / .06, 0, 1) * np.exp(-(np.maximum(since - .06, 0) / .16) ** 1.6))

    def voice(self, step):
        return float(self.loud[step % len(self.loud)])

    def track(self, name, t, default=0.0):
        points = self.tracks.get(name)
        if not points:
            return default
        t = t % self.seconds
        for (t0, a), (t1, b) in zip(points, points[1:]):
            if t0 <= t <= t1:
                return a + (b - a) * float(ease((t - t0) / (t1 - t0)))
        return points[-1][1]


MOODS = {m.name: m for m in (
    Mood("idle", 6, {"lid": [(0, .74), (2.6, .74), (3.0, .06), (3.35, .06), (3.9, .74), (6, .74)],
                     "yaw": [(0, -.16), (1.8, -.16), (3.8, .22), (4.5, .22), (6, -.16)]}),
    Mood("listening", 5, {"lid": blink(4.2)}),
    Mood("thinking", 6, {"lid": blink(3.05),
                         "yaw": [(0, .46), (3.0, .46), (3.3, .30), (5.5, .30), (5.8, .46), (6, .46)],
                         "pitch": [(0, -.38), (3.0, -.38), (3.3, -.48), (5.5, -.48), (5.8, -.38), (6, -.38)]}),
    Mood("speaking", 5, {"lid": blink(4.45), "yaw": [(0, 0), (.9, -.13), (2.2, .12), (3.6, -.08), (4.6, 0), (5, 0)]},
         ((.15, .9), (.50, .55), (.80, 1.), (1.22, .7), (1.55, .95), (2.15, 1.), (2.50, .6), (2.85, .9), (3.25, .7), (3.60, 1.))),
    Mood("working", 6, {"lid": blink(1.6)}),
    Mood("done", 4),
    Mood("question", 6, {"lid": blink(4.6)}),
    Mood("trouble", 6, {"yaw": [(0, -.10), (.8, -.10), (1.3, .32), (3.4, .32), (4.6, 0), (6, -.10)],
                        "pitch": [(0, 0), (.8, 0), (1.3, .22), (3.4, .22), (4.6, 0), (6, 0)]}),
    Mood("asleep", 6),
)}
