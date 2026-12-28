"""Pictures and clips in the shape that the ball takes. Needs ffmpeg and ffprobe."""
import json
import subprocess
import tempfile
from pathlib import Path

from . import jpeg
from .draw import BIG, SIZE

LONGEST = 300       # seconds, the limit in the maker's app; nobody tried more
CLIP = ["-c:v", "libx264", "-preset", "slow", "-g", "48", "-crf", "24", "-r", "24",
        "-profile:v", "main", "-pix_fmt", "yuv420p"]
SOUND = ["-c:a", "aac", "-b:a", "64k"]
PLANES = ["-pix_fmt", "yuvj444p", "-frames:v", "1", "-f", "rawvideo", "-"]     # for jpeg.py
CROP = "scale=480:480:force_original_aspect_ratio=increase:flags=lanczos,crop=480:480,setsar=1"
WHOLE = "scale=480:480:force_original_aspect_ratio=decrease:flags=lanczos,pad=480:480:-1:-1:black,setsar=1"
FULL = ",scale=out_color_matrix=bt601:out_range=pc"        # the colours of a JPEG
QUIET = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]


class Unusable(Exception):
    """This file can't be shown."""


def _run(args, **kw):
    try:
        done = subprocess.run(args, capture_output=True, **kw)
    except FileNotFoundError:
        raise Unusable(f"{args[0]} is not installed") from None
    if done.returncode:
        raise Unusable(done.stderr.decode("utf-8", "replace").strip()[-400:] or f"{args[0]} failed")
    return done.stdout


def look(path):
    """-> (is it a clip?, seconds or None)"""
    out = json.loads(_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                           "stream=nb_read_packets:format=duration", "-of", "json", "file:" + str(path)]))
    if not out.get("streams"):
        raise Unusable("no picture in this file")
    frames = int(out["streams"][0].get("nb_read_packets") or 0)
    duration = out.get("format", {}).get("duration")
    return frames > 1, float(duration) if duration else None


def _jpeg(raw):
    n = SIZE * SIZE
    if len(raw) != 3 * n:
        raise Unusable("no picture in this file")
    return jpeg.encode([raw[i * n:(i + 1) * n] for i in range(3)], SIZE, SIZE)


def still(path, whole=False):
    turned = (WHOLE if whole else CROP) + FULL
    return _jpeg(_run(QUIET + ["-i", "file:" + str(path), "-vf", turned] + PLANES))


def _to_file(args, **kw):
    with tempfile.TemporaryDirectory() as d:        # mp4 can't be written into a pipe
        out = Path(d) / "clip.mp4"
        _run(args + ["-y", str(out)], **kw)
        return out.read_bytes()


def finished(path, sound):
    """Is this clip already as the ball wants it? Then it goes as it is; a second round would only cost quality."""
    out = json.loads(_run(["ffprobe", "-v", "error", "-show_entries", "format=format_name,duration:stream=codec_name,"
                           "profile,width,height,pix_fmt,r_frame_rate", "-of", "json", "file:" + str(path)]))
    kinds = [s.get("codec_name") for s in out["streams"]]
    v = out["streams"][0]
    return kinds in ([["h264"], ["h264", "aac"]] if sound else [["h264"]]) and "mp4" in out["format"]["format_name"] and \
        (v["profile"], v["width"], v["height"], v["pix_fmt"], v["r_frame_rate"]) == ("Main", SIZE, SIZE, "yuv420p", "24/1") \
        and float(out["format"]["duration"]) <= LONGEST


def clip(path, whole=False, sound=False, seconds=None):
    if not seconds and finished(path, sound):
        return Path(path).read_bytes()
    args = QUIET + ["-i", "file:" + str(path), "-t", str(min(seconds or LONGEST, LONGEST)),
                    "-vf", WHOLE if whole else CROP] + CLIP
    return _to_file(args + (SOUND if sound else ["-an"]))


def _feed(args, frames, out=None):
    try:
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE if out is None else None,
                              stderr=subprocess.PIPE) as p:
            try:
                for f in frames:
                    p.stdin.write(f.raw())
            except BrokenPipeError:
                pass
            made, err = p.communicate()
    except FileNotFoundError:
        raise Unusable("ffmpeg is not installed") from None
    if p.returncode:
        raise Unusable(err.decode("utf-8", "replace").strip()[-400:])
    return made


def _raw_input(rate):
    return QUIET[:-1] + ["-f", "rawvideo", "-pix_fmt", "pal8", "-s", f"{BIG}x{BIG}", "-r", str(rate), "-i", "-",
                         "-vf", "format=rgb24,scale=480:480:flags=area"]


def drawn_still(picture, png=False):
    args = _raw_input(1)
    if png:
        return _feed(args + ["-c:v", "png", "-f", "image2pipe", "-"], [picture])
    args[-1] += FULL
    return _jpeg(_feed(args + PLANES, [picture]))


def drawn_clip(frames, rate=24):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "clip.mp4"
        _feed(_raw_input(rate) + CLIP + ["-an", "-y", str(out)], frames, out)
        return out.read_bytes()
