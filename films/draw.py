#!/usr/bin/env python3
"""Draws the films of the moods, the way the ball wants them. Needs numpy, Pillow and ffmpeg.

python3 films/draw.py DIR [--badge WORD] [MOOD ...]        writes DIR/MOOD.mp4
python3 films/draw.py --sheet OUT.png [--badge WORD]       all moods in one picture

`ball mood` takes its films from the folder in BALL_FILMS, or from this one.
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
FFMPEG = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
# A film is sent at every change, so each kilobyte counts. The colours are BT.709 and say so: only then does full green arrive as full green.
CODE = ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:v", "libx264", "-preset", "slower", "-crf", "24", "-g", "240", "-tune", "animation", "-refs", "8", "-bf", "3",
        "-profile:v", "main", "-pix_fmt", "yuv420p", "-threads", "2", "-map_metadata", "-1", "-fflags", "+bitexact"]


@cache
def _computer(name):
    from computer import Computer
    return Computer(name)


def _frame(job):
    name, number = job
    return _computer(name).frame(number).tobytes()


def _raw(size, rate=None):
    return ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size, *(["-r", str(rate)] if rate else []), "-i", "-"]


def films(folder, names, workers):
    from motion import FPS, MOODS
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        pool.submit(int).result()               # the workers start before ffmpeg: they must not hold its input open
        for name in names:
            out, new = folder / f"{name}.mp4", folder / f".{name}.new.mp4"      # `ball live` may be reading the old one
            jobs = [(name, i) for i in range(MOODS[name].seconds * FPS)]
            with subprocess.Popen([*FFMPEG, *_raw("480x480", FPS), *CODE, "-an", "-y", str(new)], stdin=subprocess.PIPE) as p:
                for picture in pool.map(_frame, jobs, chunksize=8):
                    p.stdin.write(picture)
                p.stdin.close()
                if p.wait():
                    raise SystemExit("ffmpeg failed")
            os.replace(new, out)
            print(f"{out}  {MOODS[name].seconds} s  {out.stat().st_size / 1000:.0f} kB", flush=True)


def sheet(out, names, small=240):
    """Three in a row, each at a moment that shows what it does"""
    import numpy as np
    from PIL import Image, ImageDraw
    from motion import FPS
    moments = {"idle": 3.0 + 1.3, "speaking": .9, "thinking": 4.6, "question": .3, "trouble": .3, "working": 2.2, "asleep": 2.6}
    rows = -(-len(names) // 3)
    page = Image.new("RGB", (3 * (small + 12) + 12, rows * (small + 34) + 8))
    for i, name in enumerate(names):
        x, y = 12 + i % 3 * (small + 12), 8 + i // 3 * (small + 34)
        picture = np.frombuffer(_frame((name, round(moments.get(name, 1.0) * FPS))), np.uint8).reshape(480, 480, 3)
        page.paste(Image.fromarray(picture).resize((small, small), Image.LANCZOS), (x, y))
        ImageDraw.Draw(page).text((x + small // 2, y + small + 12), name, fill=(200, 220, 200), anchor="mm", font_size=15)
    page.save(out, optimize=True)


def main():
    from motion import MOODS
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--badge", help="the word under the screen, 1 to 10 letters (or set BALL_BADGE)")
    p.add_argument("--sheet", metavar="OUT.png")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("words", nargs="*", metavar="DIR [MOOD ...]")
    a = p.parse_intermixed_args()       # options may stand between the words
    if a.badge is not None:
        os.environ["BALL_BADGE"] = a.badge      # before the drawing code is loaded, here and in the workers
    if not a.sheet and not a.words:
        p.error("where to? python3 films/draw.py DIR")
    names = a.words[0 if a.sheet else 1:] or list(MOODS)
    if wrong := set(names) - set(MOODS):
        p.error(f"no such mood: {', '.join(sorted(wrong))}; there are {', '.join(MOODS)}")
    import computer                             # a wrong badge is told here, not by a worker
    computer.case()
    sheet(a.sheet, names) if a.sheet else films(Path(a.words[0]), names, a.workers)


if __name__ == "__main__":
    main()
