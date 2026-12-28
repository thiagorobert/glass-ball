"""What this tool has sent. The ball cannot be asked for a list, so this is the only one."""
import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

KEEP_DELETED = 50       # the clock makes a new row every minute


def default_path():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(os.environ.get("BALL_LEDGER") or Path(base) / "glass-ball" / "sent.json")


class Busy(Exception):
    """Another program of ours is talking to the ball."""


@contextmanager
def only_one(wait=0):
    """The ball takes one connection; a second one makes it drop both. So: one program at a time, and one list."""
    path = default_path().with_name("connection.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + wait
    with open(path, "a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise Busy("another program is talking to the ball right now (`ball live`, or a clock); try again") from None
                time.sleep(.1)
        yield


class Ledger:
    def __init__(self, path=None):
        self.path = Path(path or default_path())
        try:
            self.rows = json.loads(self.path.read_text())
        except FileNotFoundError:
            self.rows = []

    def _save(self):
        gone = [r["n"] for r in self.rows if r["state"] == "deleted"][:-KEEP_DELETED]
        self.rows = [r for r in self.rows if r["n"] not in gone]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(self.rows, indent=1) + "\n")
        os.replace(new, self.path)

    def begin(self, name, size, what):
        """Written BEFORE the first byte goes out, so that a broken send is known too."""
        row = {"n": max((r["n"] for r in self.rows), default=0) + 1, "name": name, "size": size, "what": what,
               "time": time.strftime("%Y-%m-%d %H:%M:%S"), "state": "sending", "ball_id": None}
        self.rows.append(row)
        self._save()
        return row

    def update(self, row, **changes):
        row.update(changes)
        self._save()

    def on_ball(self):
        return [r for r in self.rows if r["state"] != "deleted"]

    def find(self, key):
        """by our number or by the whole name; only files that this tool sent and has not deleted"""
        for r in self.on_ball():
            if key in (str(r["n"]), r["name"]):
                return r
        return None

    def certain(self):
        """How many files are on the ball for sure, as far as this list knows: broken sends don't count."""
        return sum(r["state"] == "on the ball" for r in self.rows)

    def bytes_on_ball(self):
        return sum(r["size"] for r in self.on_ball())
