"""`ball mood` and `ball live` against the pretend ball. The clock is made up, so no time passes; one test runs the real thing."""
import io
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from ballkit import cli, client, files, moods, wire  # noqa: E402
from ballkit.ledger import Ledger, only_one  # noqa: E402
from pretend import THEIRS, Pretend  # noqa: E402

DIAL = client.dial
NOON = time.mktime((2025, 1, 31, 12, 0, 0, 0, 0, -1))
SIZE = 20000                            # of each made-up film
PING = '#!/bin/sh\n[ -e "$AIR/ball" ]\n'


class Air(moods.Pings):
    """Pings without pinging"""

    def __init__(self):
        super().__init__("nowhere")
        self.there = True

    def look(self, t):
        self.hear(self.there, t)


class Case(unittest.TestCase):
    faults = {}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        (self.dir / "films").mkdir()
        for name in ("idle", "asleep", "thinking", "working", "done", "question"):
            (self.dir / "films" / f"{name}.mp4").write_bytes(name.encode().ljust(SIZE, b"."))
        env = {"BALL_LEDGER": str(self.dir / "sent.json"), "BALL_FILMS": str(self.dir / "films"), "BALL_MB_A_DAY": "", "BALL_VIA": ""}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(client.time, "sleep", lambda s: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.ball = Pretend(**self.faults)
        self.addCleanup(self.ball.server.close)

    def moods(self):
        return [d.rstrip(b".").decode() for n, d in self.ball.files.items() if n not in THEIRS]

    def expect(self, *names):
        self.assertEqual(self.moods(), list(names))
        for name, data in THEIRS.items():
            self.assertEqual(self.ball.files.get(name), data)
        self.assertFalse(self.ball.wiped)

    def dial(self):
        """No time passes here, so the pretend ball may not have seen yet that the last connection is over."""
        end = time.monotonic() + 5
        while self.ball.open and time.monotonic() < end:
            threading.Event().wait(.001)
        return DIAL("127.0.0.1", self.ball.port)


class Live(Case):
    def setUp(self):
        super().setUp()
        self.out = io.StringIO()
        quiet = redirect_stdout(self.out)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.t, self.air = NOON, Air()
        self.live = self.make()

    def make(self):
        return moods.Live(self.dial, self.air, clock=lambda: self.t, pause=0)

    def run_for(self, seconds):
        for _ in range(round(seconds / .5)):
            self.t += .5
            self.live.step()

    def tell(self, name, seconds=None):
        moods.tell(name, seconds, self.t)

    def test_one_film_at_a_time_and_never_none(self):
        self.ball.files.clear()
        self.run_for(5)
        self.assertEqual(self.moods(), ["idle"])                    # nobody has said anything yet
        for name in ("thinking", "working", "question", "asleep"):
            self.tell(name)
            self.run_for(5)
            self.assertEqual(self.moods(), [name])
        self.assertFalse(self.ball.emptied)
        self.assertEqual((self.ball.commands, self.ball.complaints), (["mode switch"], []))

    def test_other_files_stay(self):
        with client.Ball(*self.dial()) as b:
            files.send(b, Ledger(), b"cat", wire.VIDEO, "cat.mp4", tell=lambda _: None)
        self.run_for(5)
        self.tell("thinking")
        self.run_for(5)
        self.expect("cat", "thinking")

    def test_calm(self):
        """Four seconds between two changes; then what is true at that moment, and nothing is caught up on."""
        self.run_for(5)
        self.tell("thinking")
        self.run_for(1)
        for name in ("working", "question", "done"):
            self.tell(name)
            self.run_for(.5)
        self.expect("thinking")
        self.run_for(4)
        self.expect("done")
        self.assertEqual(self.ball.connections, 3)

    def test_for_a_while(self):
        self.tell("done", 30)
        self.run_for(29)
        self.expect("done")
        self.run_for(2)
        self.expect("idle")

    def test_nothing_is_sent_twice(self):
        self.tell("working")
        self.run_for(600)
        self.tell("working")
        self.run_for(60)
        self.assertEqual(self.ball.connections, 1)

    def test_gone_and_back(self):
        self.run_for(5)
        self.air.there = False
        self.run_for(moods.KNOWN + 1)
        self.tell("thinking")
        self.run_for(20)
        self.tell("done")
        self.run_for(20)
        self.expect("idle")
        self.air.there = True
        self.run_for(1)
        self.expect("done")                                         # only what is true now
        self.assertEqual(self.ball.commands, ["mode switch"] * 2)   # it may have been switched off: told again
        self.assertEqual(self.out.getvalue().count("is there"), 2)
        self.assertEqual(self.out.getvalue().count("is gone"), 1)

    def test_nobody_answers(self):
        self.run_for(5)
        port, self.ball.port = self.ball.port, 1                    # pings are answered, the door is shut
        self.tell("question")
        self.run_for(300)
        self.assertEqual(self.out.getvalue().count("did not work"), 3)
        self.ball.port = port
        self.run_for(61)
        self.expect("question")

    def test_the_daily_limit(self):
        with mock.patch.dict(os.environ, BALL_MB_A_DAY=str(5 * SIZE / 1e6)):
            for name in ("thinking", "working", "done", "thinking", "working"):
                self.tell(name)
                self.run_for(5)
            self.expect("working")
            for name in ("question", "done", "thinking"):
                self.tell(name)
                self.run_for(5)
                self.expect("idle")                                 # one last film, so that no question stays there all day
            self.assertEqual(self.ball.connections, 6)
            self.assertEqual(self.out.getvalue().count("until midnight"), 1)
            self.live = self.make()                                 # a new start does not forget what was written
            self.run_for(5)
            self.expect("idle")
            self.t += 13 * 3600                                     # the next day
            self.run_for(1)
            self.expect("thinking")

    def test_a_film_that_is_missing(self):
        self.tell("question")
        (self.dir / "films/question.mp4").unlink()
        self.run_for(30)
        self.expect()
        self.assertEqual(self.out.getvalue().count("no film"), 1)
        self.tell("done")
        self.run_for(1)
        self.expect("done")

    def test_beyond_the_limit_without_idle(self):
        (self.dir / "films/idle.mp4").unlink()
        with mock.patch.dict(os.environ, BALL_MB_A_DAY=str(SIZE / 1e6)):
            for name in ("done", "thinking"):
                self.tell(name)
                self.run_for(30)
        self.expect("done")
        self.assertEqual(len(self.out.getvalue().splitlines()), 4)  # there, done, the limit, no idle: each said once

    def test_a_film_that_is_on_the_list_only(self):
        """The ball hangs up when it is to delete a file that isn't there (it was emptied with the app). The film is there all the same."""
        self.run_for(5)
        for n in list(self.ball.files):
            if n not in THEIRS:
                del self.ball.files[n]
        self.tell("thinking")
        self.run_for(5)
        self.expect("thinking")
        self.assertEqual([r["what"] for r in Ledger().on_ball()], ["mood thinking"])

    def test_it_waits_for_other_commands(self):
        self.run_for(5)
        self.tell("done")
        with only_one():
            self.run_for(5)
            self.expect("idle")
        self.run_for(5)
        self.expect("done")
        self.assertNotIn("did not work", self.out.getvalue())
        self.assertEqual(self.ball.complaints, [])

    def test_no_question_stays_behind(self):
        for name, then in (("question", "idle"), ("asleep", "asleep")):
            with self.subTest(name), mock.patch.object(moods.signal, "signal"):
                self.tell(name)
                self.run_for(5)
                self.live.stop()
                self.live.run()
                self.expect(then)
                self.live = self.make()

    def test_only_the_last_days_are_kept(self):
        days = {f"2024-01-{d:02d}": {"changes": 1, "bytes": 1} for d in range(1, 32)} | {f"2024-03-{d:02d}": {} for d in range(1, 32)}
        moods._write(moods.beside("wear.json"), days)
        self.run_for(1)
        kept = json.loads(moods.beside("wear.json").read_text())
        self.assertEqual((len(kept), kept["2025-01-31"]), (moods.KEEP_DAYS, {"changes": 1, "bytes": SIZE}))


class Broken(Live):
    """The connection breaks in the first film."""
    faults = {"drop_at": 1}

    def test_a_broken_send(self):
        self.run_for(1)
        self.expect()
        self.assertEqual(Ledger().rows[0]["state"], "unfinished")
        del self.ball.faults["drop_at"]
        self.run_for(60)
        self.expect("idle")
        self.assertEqual([r["state"] for r in Ledger().rows], ["deleted", "on the ball"])
        self.assertEqual(moods.today(self.t)["bytes"], 2 * SIZE)    # the broken one has been written too


for _name in [n for n in dir(Live) if n.startswith("test_")]:
    setattr(Broken, _name, None)


class Command(Case):
    def run_ball(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(client, "dial", lambda *a: self.dial()):
            code = cli.main(["--host", "127.0.0.1", "--port", str(self.ball.port), *words])
        return code, out.getvalue() + err.getvalue()

    def test_without_live_it_goes_there_itself(self):
        self.assertEqual(self.run_ball("mood", "thinking")[0], 0)
        self.expect("thinking")
        code, text = self.run_ball("mood", "done")
        self.expect("done")
        self.assertIn("ball live", text)                            # who holds the Wi-Fi?
        self.assertEqual(self.ball.complaints, [])

    def test_with_live_it_only_says_so(self):
        with moods.alone() as free:
            self.assertTrue(free)
            code, text = self.run_ball("mood", "done", "--for", "30")
            self.assertEqual((code, text[:10]), (0, "told: done"))
            self.assertEqual(self.run_ball("live")[0], 2)           # only one at a time
        self.assertEqual((self.ball.connections, moods.told()), (0, "done"))
        self.assertEqual(moods.told(time.time() + 31), "idle")

    def test_hooks_hear_nothing_and_forbid_nothing(self):
        self.assertEqual(self.run_ball("mood", "thinking", "--tell"), (0, ""))
        code, text = self.run_ball("mood", "dancing", "--tell")
        self.assertEqual(code, 1)
        self.assertIn("thinking", text)                             # it says which there are
        self.assertEqual(self.ball.connections, 0)
        self.assertEqual(moods.told(), "thinking")

    def test_the_example_for_claude_code(self):
        """A hook that ends with 2 forbids what Claude Code was about to do, and some of them pass on what they print."""
        hooks = json.loads((HERE.parent / "examples/claude-code-hooks.json").read_text())["hooks"]
        said = [h["command"] for groups in hooks.values() for g in groups for h in g["hooks"]]
        self.assertGreaterEqual(len(said), 5)
        for command in said:
            ball, _, rest = command.removesuffix(" || true").partition(" ")
            self.assertEqual((ball, command[-8:]), ("ball", " || true"))
            self.assertIn("--tell", rest)
            self.assertEqual(self.run_ball(*rest.split()), (0, ""), command)

    def test_what_makes_no_sense(self):
        (self.dir / "secret.mp4").write_bytes(b"x")
        for words in (["dancing"], ["../secret"], ["done", "--for", "30"], ["done", "--for", "0"], ["done", "--for", "-3"]):
            self.assertEqual(self.run_ball("mood", *words)[0], 2, words)
        self.assertEqual((self.ball.connections, moods.told()), (0, None))

    def test_the_daily_limit(self):
        with mock.patch.dict(os.environ, BALL_MB_A_DAY=str(1.5 * SIZE / 1e6)):
            self.assertEqual(self.run_ball("mood", "done")[0], 0)
            code, text = self.run_ball("mood", "thinking")
            self.assertEqual(code, 2)
            self.assertIn("limit", text)
            self.expect("done")

    def test_what_there_is(self):
        text = self.run_ball("mood")[1]
        self.assertIn("asleep, done, idle", text)
        self.assertIn("not running", text)
        self.assertEqual(self.ball.connections, 0)

    def test_it_says_that_others_are_there(self):
        with client.Ball(*self.dial()) as b:
            files.send(b, Ledger(), b"cat", wire.VIDEO, "cat.mp4", tell=lambda _: None)
        self.assertIn("1 other file", self.run_ball("mood", "done")[1])
        self.expect("cat", "done")


class Whole(unittest.TestCase):
    """`ball live` as a program of its own, with the real films, and a pretend `ping` instead of a Wi-Fi."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        (self.dir / "ping").write_text(PING)
        (self.dir / "ping").chmod(0o755)
        self.ball = Pretend()
        self.addCleanup(self.ball.server.close)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("BALL_")}, "AIR": d.name, "PATH": f"{d.name}:{os.environ['PATH']}",
                    "XDG_STATE_HOME": d.name, "BALL_HOST": "127.0.0.1", "BALL_PORT": str(self.ball.port)}
        self.names = {f.read_bytes(): f.stem for f in moods.FILMS.glob("*.mp4")}
        self.live = subprocess.Popen([HERE.parent / "ball", "live"], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(lambda: (self.live.kill(), self.live.wait(), self.live.stdout.close()))

    def mood(self, *words):
        subprocess.run([HERE.parent / "ball", "mood", *words], env=self.env, check=True)

    def until(self, name, seconds=12):
        end, now = time.time() + seconds, None
        while time.time() < end:
            now = [self.names.get(d) for n, d in list(self.ball.files.items()) if n not in THEIRS]
            if now == [name]:
                return
            time.sleep(.05)
        self.live.kill()
        self.fail(f"{now}, not {name}\n{self.live.communicate()[0]}")

    def test_a_short_life(self):
        time.sleep(.5)
        self.assertEqual(self.ball.connections, 0)      # the ball is off
        (self.dir / "ball").touch()                     # somebody switches it on
        self.until("idle")
        self.mood("thinking", "--tell")
        self.until("thinking")
        self.mood("done", "--for", "6")         # it may wait 4 s for its turn
        self.until("done")
        self.until("idle")
        self.mood("question")
        self.until("question")
        self.live.send_signal(signal.SIGTERM)
        out = self.live.communicate(timeout=10)[0]
        self.assertEqual(self.live.returncode, 0, out)
        self.until("idle", 1)
        self.assertNotIn("Traceback", out)
        self.assertEqual(self.ball.complaints, [])


class Pings(unittest.TestCase):
    def test_they_end_when_nobody_listens(self):
        """Through ssh nobody can stop the pings on the other computer: they must end by themselves."""
        with tempfile.TemporaryDirectory() as d:
            for name in ("ping", "ball"):
                (Path(d) / name).write_text(PING)
                (Path(d) / name).chmod(0o755)
            with mock.patch.dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", AIR=d):
                pings = moods.Pings("nowhere", every=.1)
                pings.look(NOON)
                process = pings.process
                select.select([process.stdout], [], [], 5)
                self.assertEqual(process.stdout.read(5), b"here\n")
                process.stdout.close()
                process.wait(5)

    def test_through_another_computer(self):
        command = moods.Pings("192.168.1.9", via="other").command
        self.assertEqual((command[0], command[-2]), ("ssh", "other"))
        self.assertIn("192.168.1.9", command[-1])


if __name__ == "__main__":
    unittest.main()
