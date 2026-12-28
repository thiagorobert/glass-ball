"""The films of the moods: does each end where it began, does it go to the ball unchanged, and does it hide what the ball writes?
Needs numpy and Pillow; without them these tests are left out."""
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE), str(HERE / "films")]
os.environ.pop("BALL_BADGE", None)
from ballkit import media, moods  # noqa: E402

try:
    import numpy as np
    import computer
    import sign
    from motion import MOODS
except ImportError:
    np, MOODS = None, {}


@cache
def pictures(name, rate=4):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", moods.FILMS / f"{name}.mp4", "-vf", f"fps={rate},scale=in_color_matrix=bt709",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 480, 480, 3)


@unittest.skipUnless(np, "needs numpy and Pillow")
class Films(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(pictures, MOODS))

    def each(self):
        for name in MOODS:
            with self.subTest(name):
                yield name

    def test_there_is_one_for_each_mood_and_it_goes_as_it_is(self):
        self.assertEqual(moods.names(), sorted(MOODS))
        for name in self.each():
            film = moods.FILMS / f"{name}.mp4"
            self.assertTrue(media.finished(film, sound=False))
            self.assertEqual(media.look(film), (True, MOODS[name].seconds))
            self.assertLess(film.stat().st_size, 100_000)           # it is sent at every change

    def test_the_end_is_the_beginning(self):
        for name in self.each():
            film = computer.Computer(name)
            self.assertTrue((film.frame(0) == film.frame(film.frames)).all())
            for track, points in MOODS[name].tracks.items():
                self.assertEqual((points[0][1], points[0][0]), (points[-1][1], 0), track)
                times = [t for t, _ in points]
                self.assertEqual(times, sorted(times))

    def test_what_the_ball_writes_vanishes(self):
        """It writes in pure green: so there must be pure green behind it, at every moment."""
        for name in self.each():
            for (left, top, right, bottom), least in ((sign.WIFI, 225), (sign.NAME, 225), (sign.PILL, 245)):
                zone = pictures(name)[:, top:bottom, left:right].astype(int)
                self.assertGreaterEqual(zone[..., 1].min(), least)
                self.assertLess(zone[..., [0, 2]].max(), 45)

    def test_the_night_is_dark(self):
        """People may sleep in that room: only the lamps behind the ball's own signs are bright."""
        night, day = pictures("asleep")[..., 1], pictures("idle")[..., 1]
        self.assertLess(night.mean(), day.mean() / 3)
        self.assertLess((night > 200).mean(), .035)
        self.assertLess(np.median(night), 12)

    def test_the_badge(self):
        """Bright letters on a dark plate at any moment, faint ones at night"""
        for name in self.each():
            badge = pictures(name)[:, 348:368, 188:292, 1]
            low, high = (60, 110) if name == "asleep" else (200, 256)
            self.assertTrue(.25 < ((badge > low) & (badge < high)).mean() < .55)
            self.assertGreater((badge < 45).mean(), .30)

    def test_other_words_on_the_badge(self):
        room = computer.away((240 - 56, 351.5, 240 + 56, 380.5), 5)      # the plate, with a little edge
        for word in ("HELLO", "A", "ROBOT 7", "X-RAY.2025", *[c for c in computer.STROKES if c != " "]):
            with self.subTest(word):
                ink = computer.letters(word, 240, 366)
                self.assertGreater(ink.max(), .99)
                self.assertEqual(ink[room > 0].max(), 0)
        for word in ("", "   ", "ÄÖÜ", "MUCH TOO LONG"):
            with self.subTest(word), self.assertRaises(SystemExit):
                computer.letters(word, 240, 366)
        shapes = {computer.letters(c, 240, 366).tobytes() for c in computer.STROKES if c != " "}
        self.assertEqual(len(shapes), len(computer.STROKES) - 2)            # all different, but for O and 0


if __name__ == "__main__":
    unittest.main()
