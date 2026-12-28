"""Moods: a mood is a film in a folder, and one of them is on the ball. `ball mood NAME` says which; `ball live` stays with the ball,
holds its Wi-Fi on, and shows a mood as soon as somebody says it.

The new film is sent first and the one before is deleted afterwards, so the ball is never without a film.
"""
import fcntl
import json
import os
import re
import select
import shlex
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from . import client, wire
from .files import Refused, remove, say, send
from .ledger import Busy, Ledger, default_path, only_one

FILMS = Path(__file__).resolve().parent.parent / "films"
REST = "idle"                       # after `--for`, beyond the daily limit, and when `ball live` ends
QUIET = {"idle", "asleep"}          # may stay when nobody looks after the ball any more
MB_A_DAY = 150
GAP = 4                             # seconds between two changes, so that it stays calm
PING_EVERY = 10                     # seconds; after less than a minute of silence the ball switches its Wi-Fi off
KNOWN = 25                          # seconds that the last answered ping counts
AGAIN = 60                          # seconds until the way to the other computer is tried again
RETRY = (5, 15, 30, 60)             # seconds until a change that failed is tried again
LOOK = .3                           # seconds between two looks at what was said
KEEP_DAYS = 60                      # in wear.json
PINGS = 'while :; do if ping -c1 -W2 "$1" >/dev/null 2>&1; then echo here && sleep "$2"; else echo gone && sleep 2; fi || exit; done'


NAME = re.compile(r"[\w-]+")


class Unknown(Exception):
    """There is no film for this mood."""


class Enough(Exception):
    """The daily limit is reached."""


def films():
    return Path(os.environ.get("BALL_FILMS") or FILMS)


def names():
    return sorted(f.stem for f in films().glob("*.mp4") if NAME.fullmatch(f.stem))


def film(name):
    """-> the bytes of the film for this mood"""
    path = films() / f"{name}.mp4"
    if not NAME.fullmatch(name) or not path.is_file():
        raise Unknown(f"no film for the mood {name!r}; there are: {', '.join(names()) or 'none'} (in {films()})")
    return path.read_bytes()


def limit():
    """Bytes a day"""
    return float(os.environ.get("BALL_MB_A_DAY") or MB_A_DAY) * 1e6


def beside(name):
    return default_path().with_name(name)


def _read(path):
    try:
        got = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(f".{os.getpid()}.new")       # several programs may say a mood at once
    new.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(new, path)


# ---- what was said

def tell(name, seconds=None, now=None):
    film(name)                      # is there one?
    now = time.time() if now is None else now
    _write(beside("mood.json"), {"mood": name, "until": now + seconds if seconds else None})


def told(now=None):
    """-> the mood that counts at this moment, or None if nobody has said one"""
    got = _read(beside("mood.json"))
    until = got.get("until")
    return REST if until and (time.time() if now is None else now) >= until else got.get("mood")


@contextmanager
def alone():
    """Only one `ball live` at a time. -> True: that is this program now; False: another one is running"""
    path = beside("live.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


# ---- what was written to the ball, day by day

def _day(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))


def today(now):
    return {"changes": 0, "bytes": 0, **_read(beside("wear.json")).get(_day(now), {})}


def _count(size, now):
    days, day = _read(beside("wear.json")), today(now)
    days[_day(now)] = {"changes": day["changes"] + 1, "bytes": day["bytes"] + size}
    _write(beside("wear.json"), dict(sorted(days.items())[-KEEP_DAYS:]))


# ---- one change

def change(ball, ledger, name, now, stay=True, strict=True):
    """Sends the film for a mood, then takes off the one before. `stay`: first tell the ball to stay on one film.
    strict: beyond the daily limit nothing is sent."""
    data = film(name)
    if strict and today(now)["bytes"] + len(data) > limit():
        raise Enough(f"{limit() / 1e6:.0f} MB were written to the ball today, that is the limit (BALL_MB_A_DAY)")
    if stay:
        ball.param("mode switch")
    _count(len(data), now)          # before it goes out: a broken send has been written too
    new = send(ball, ledger, data, wire.VIDEO, f"mood {name}", tell=lambda _: None)
    old = [r for r in ledger.on_ball() if r is not new and r["what"].startswith("mood ")]
    for row in sorted(old, key=lambda r: r["state"] != "on the ball"):      # the certain ones first
        try:
            remove(ball, ledger, row)
        except client.BallError as e:
            ledger.update(row, state="deleted", note=str(e))
        except client.Lost as e:    # the ball says "I don't have that" by hanging up; the rest goes at the next change
            ledger.update(row, state="deleted", note=str(e))
            break
    return len(data)


def others(ledger):
    """Files that `ball show` and the like have sent: when a film is deleted, the ball may jump to one of them."""
    return [r for r in ledger.on_ball() if not r["what"].startswith("mood ")]


# ---- staying with the ball

class Pings:
    """Holds the ball's Wi-Fi with a ping now and then, from the computer that is in it. Nothing is installed there."""

    def __init__(self, host, via=None, every=PING_EVERY):
        self.command = ["sh", "-c", PINGS, "-", host, str(every)]
        if via:
            self.command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15",
                            "-o", "ServerAliveCountMax=2", "--", via, shlex.join(self.command)]
        self.process, self.tried, self.heard, self.rest = None, None, None, b""
        self.came = 0               # how often the ball has come (back)

    def stop(self):
        if self.process:
            os.killpg(self.process.pid, signal.SIGTERM)         # the shell and its ping
            self.process.wait()
            self.process.stdout.close()
            self.process = None

    def look(self, t):
        if self.process and self.process.poll() is not None:
            say("The pings have stopped; trying again every minute.")
            self.process.stdout.close()
            self.process = None
        if not self.process:
            if self.tried is None or t - self.tried >= AGAIN:
                self.tried, self.rest = t, b""
                self.process = subprocess.Popen(self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, start_new_session=True)
                os.set_blocking(self.process.stdout.fileno(), False)
            return
        try:
            new = os.read(self.process.stdout.fileno(), 65536)
        except BlockingIOError:
            return
        *lines, self.rest = (self.rest + new).split(b"\n")
        for line in lines:
            self.hear(line.strip() == b"here", t)

    def hear(self, there, t):
        if there and not self.here(t):
            self.came += 1
            say("The ball is there.")
        if there:
            self.heard = t

    def here(self, t):
        return self.heard is not None and t - self.heard < KNOWN

    def wait(self, seconds):
        """Sleeps, but wakes when a ping has something to say."""
        if self.process and self.process.poll() is None:
            select.select([self.process.stdout], [], [], seconds)
        else:
            time.sleep(seconds)


class Live:
    """The loop of `ball live`. It talks to the ball only for a moment at each change; in between there are the pings."""

    def __init__(self, dial, pings, clock=time.time, pause=.3):
        self.dial, self.pings, self.clock, self.pause = dial, pings, clock, pause
        self.shown, self.at = None, 0           # None: nobody knows what the ball shows
        self.came, self.stay = 0, True          # stay: it must be told to stay on one film
        self.failed, self.not_before = 0, 0
        self.said, self.stopping, self.was_here = set(), False, False

    def once(self, text, t):
        """Each thing once a day: the loop comes by here three times a second."""
        if (_day(t), text) not in self.said:
            self.said.add((_day(t), text))
            say(text)

    def step(self):
        t = self.clock()
        self.pings.look(t)
        if self.pings.came != self.came:        # it may have been switched off and on
            self.came, self.shown, self.stay, self.not_before = self.pings.came, None, True, 0
        here = self.pings.here(t)
        if self.was_here and not here:
            say("The ball is gone. Is it on? Its Wi-Fi comes back when it is switched off and on.")
        self.was_here = here
        if not here or t < self.not_before or t - self.at < GAP:
            return
        name = told(t) or REST
        if name != self.shown:
            self.show(name, t)

    def show(self, name, t):
        """Always what is true now; what was said in between is not caught up on."""
        try:
            used = today(t)["bytes"] + len(film(name)) > limit()
            if used:
                self.once(f"{today(t)['bytes'] / 1e6:.0f} MB written today, that is the limit: only {REST} until midnight.", t)
                name = REST
                if self.shown == REST:
                    return
            began = time.monotonic()
            with only_one(), client.Ball(*self.dial()) as ball:
                size = change(ball, Ledger(), name, t, self.stay, strict=not used)
                self.stay = False
                time.sleep(self.pause)          # not to hang up at once: the app waits a moment too
        except Unknown as e:
            return self.once(str(e), t)
        except Busy:
            self.not_before = t + 2             # another command is talking to the ball: this can wait
            return
        except (client.Lost, client.BallError, Refused, Enough, OSError) as e:
            self.not_before = t + RETRY[min(self.failed, len(RETRY) - 1)]
            self.failed += 1
            self.shown, self.stay = None, True
            if self.failed in (1, 2, 3, 10):
                say(f"That did not work ({self.failed}): {e}")
            return
        self.failed, self.shown, self.at = 0, name, self.clock()
        day = today(t)
        say(f"{name}: {size / 1000:.0f} kB in {time.monotonic() - began:.1f} s; {day['changes']} changes and {day['bytes'] / 1e6:.1f} MB today")

    def run(self):
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, self.stop)
        while not self.stopping:
            began = time.monotonic()
            self.step()
            self.pings.wait(max(.05, LOOK - (time.monotonic() - began)))
        t = self.clock()
        if self.shown and self.shown not in QUIET and self.pings.here(t):
            self.show(REST, t)                  # a question mark must not stay when nobody takes it back
        self.pings.stop()

    def stop(self, *_):
        self.stopping = True
