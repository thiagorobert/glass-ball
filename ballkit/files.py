"""Puts a file on the ball and takes it off again, and keeps the list. Used by all commands."""
import datetime
import time

from . import client, wire

BUDGET = 20 * 1000 * 1000       # bytes that this tool allows itself on the ball; nobody knows how much really fits
SUFFIX = {wire.IMAGE: ("image", "jpg"), wire.VIDEO: ("video", "mp4")}


class Refused(Exception):
    """This tool won't do that."""


def say(text):
    print(text, flush=True)


def file_name(file_type, now=None):
    """image_20250131163005123.jpg: this form is known to work"""
    now = now or datetime.datetime.now()
    word, suffix = SUFFIX[file_type]
    return f"{word}_{now:%Y%m%d%H%M%S}{now.microsecond // 1000:03d}.{suffix}"


def send(ball, ledger, data, file_type, what, tell=say):
    """-> its row in the list"""
    if ledger.bytes_on_ball() + len(data) > BUDGET:
        raise Refused(f"this tool's own files would pass {BUDGET // 1000000} MB on the ball; delete some first (ball list)")
    row = ledger.begin(file_name(file_type), len(data), what)
    start = time.monotonic()
    try:
        ball_id = ball.send_file(row["name"], data, file_type)
    except client.BallError as e:
        ledger.update(row, state="refused", note=str(e))
        raise
    except BaseException as e:      # also Ctrl-C: what the ball kept is unknown
        ledger.update(row, state="unfinished", note=str(e) or type(e).__name__)
        tell(f"Stopped in the middle of number {row['n']}. If a part of it is on the ball: ball delete {row['n']}")
        raise
    ledger.update(row, state="on the ball", ball_id=ball_id)
    tell(f"number {row['n']}: {what}, {len(data) / 1000:.0f} kB in {time.monotonic() - start:.1f} s")
    return row


def remove(ball, ledger, row):
    ball.delete(row["name"])
    ledger.update(row, state="deleted")
