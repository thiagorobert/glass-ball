"""What the ball itself writes over every picture while its Wi-Fi is on, imitated: to look at a film as it will be on the ball.

Measured on photos of the real ball: the battery against a white spot of known size and place (six photos, they agree
within a pixel), the letters against coloured stripes. In pixels of a film: (left, top, right, bottom). Over a still picture the ball
writes about 9 pixels higher.

python3 films/sign.py FILM OUT.mp4 [--no-cable]      three rounds of a film as it will be on the ball; needs numpy, Pillow, ffmpeg
"""
import subprocess
import sys

import numpy as np

PILL = (220, 147, 260, 167)             # the white battery sign while the ball charges
FULL = (222.5, 149.5, 256.5, 164.5)     # the most that its green part takes; it grows from the left
WIFI, NAME = (136, 113, 165, 135), (189, 119, 314, 138)     # for a name like MEB_XXXX; its "_" reaches lowest
NAMED = "MEB_XXXX"                      # made up
ROUND = 5.06                            # seconds from empty to full, then at once from the beginning
WHITE, GREEN = np.array([255, 255, 255], np.float32), np.array([0, 255, 0], np.float32)
_y, _x = np.mgrid[0:480, 0:480].astype(np.float32) + .5


def inside(box, radius=99.0, soft=1.0, more=0.0):
    """0 to 1: a box with round corners, `more` pixels larger on every side"""
    left, top, right, bottom = box[0] - more, box[1] - more, box[2] + more, box[3] + more
    w, h = (right - left) / 2, (bottom - top) / 2
    r = min(radius + more, w, h)
    dx, dy = np.abs(_x - (left + right) / 2) - w + r, np.abs(_y - (top + bottom) / 2) - h + r
    d = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r
    return np.clip(.5 - d / soft, 0, 1)


def _part(width):
    """The green part: narrow it is an ellipse, wide a box with round ends."""
    left, top, _, bottom = FULL
    if width < .3:
        return np.zeros_like(_x)
    h = (bottom - top) / 2
    if width >= 2 * h:
        return inside((left, top, left + width, bottom))
    e = np.hypot((_x - left - width / 2) / (width / 2), (_y - top - h) / h)
    return np.clip(.5 - (e - 1) * width / 2, 0, 1)


def _letters():
    from PIL import Image, ImageDraw, ImageFont
    big = 4
    image = Image.new("L", (480 * big, 480 * big))
    draw = ImageDraw.Draw(image)
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(path, 23 * big)
            break
        except OSError:
            font = ImageFont.load_default()
    left, top, right, bottom = draw.textbbox((0, 0), NAMED, font=font)
    text = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(text).text((-left, -top), NAMED, font=font, fill=255)
    x0, y0, x1, y1 = (v * big for v in NAME)
    image.paste(text.resize((x1 - x0, y1 - y0)), (x0, y0))
    x0, y0, x1, y1 = (v * big for v in WIFI)
    cx, w = (x0 + x1) / 2, 5 * big
    for r in (.98, .62):
        draw.arc((cx - r * 21 * big, y1 - r * 22 * big, cx + r * 21 * big, y1 + r * 20 * big), 225, 315, 255, w)
    draw.ellipse((cx - 3 * big, y1 - 6 * big, cx + 3 * big, y1), 255)
    return np.asarray(image.resize((480, 480), Image.BOX), np.float32) / 255


_text = None


def over(picture, t, shift=(0, 0), letters=GREEN, cable=True):
    """`picture` (480 x 480 x 3) as the ball shows it at `t` seconds. `shift`: if it was measured wrongly by that much."""
    global _text
    if _text is None:
        _text = _letters()
    out = picture.astype(np.float32)
    layers = [(_text, letters)]
    if cable:
        layers += [(inside(PILL), WHITE), (_part((t / ROUND % 1) * (FULL[2] - FULL[0])), GREEN)]
    for cover, colour in layers:
        cover = np.roll(cover, (shift[1], shift[0]), (0, 1))[..., None]
        out = out * (1 - cover) + colour * cover
    return np.clip(out + .5, 0, 255).astype(np.uint8)


def film(source, target, cable=True, rounds=3):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", source, "-vf", "scale=in_color_matrix=bt709", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    pictures = np.frombuffer(raw, np.uint8).reshape(-1, 480, 480, 3)
    with subprocess.Popen(["ffmpeg", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "480x480", "-r", "24", "-i", "-",
                           "-vf", "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                           "-y", target], stdin=subprocess.PIPE) as p:
        for i in range(rounds * len(pictures)):
            p.stdin.write(over(pictures[i % len(pictures)], i / 24, cable=cable).tobytes())


if __name__ == "__main__":
    film(*[w for w in sys.argv[1:] if w != "--no-cable"][:2], cable="--no-cable" not in sys.argv)
