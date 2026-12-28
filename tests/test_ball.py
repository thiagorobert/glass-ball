"""python3 -m unittest discover tests      (against the pretend ball, never the real one)"""
import io
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from ballkit import cli, client, faces, files, media, wire  # noqa: E402
from ballkit.ledger import Ledger  # noqa: E402
from pretend import THEIRS, Pretend  # noqa: E402

PNG = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i"]


def ball_at(pretend, wait=2.0):
    sock, helper = client.dial("127.0.0.1", pretend.port)
    return client.Ball(sock, helper, wait, wait)


class Wire(unittest.TestCase):
    def test_heartbeat_is_what_the_real_ball_answered(self):
        real = bytes.fromhex("504343430001ff001000000001002aab")
        self.assertEqual(wire.packet(wire.HEARTBEAT, 1), real)
        self.assertEqual(wire.check(real), (wire.HEARTBEAT, 1, b""))

    def test_layout_of_each_body(self):
        self.assertEqual(wire.send_file_body("a.jpg", b"123456789", 1).hex(),
                         "0500" "612e6a7067" "0900000000000000" "0100" "2639f4cb")
        self.assertEqual(wire.content_body(7, 2, b"xy").hex(), "07000000" "02000000" "02000000" "7879")
        self.assertEqual(wire.delete_body("a.jpg").hex(), "0500" "612e6a7067" "0000" "00000000")
        body = wire.param_body("brightness +")
        self.assertEqual((len(body), body[:12], body[12:256], body[256:]),
                         (270, b"brightness +", bytes(244), b"\x0c\0brightness +"))

    def test_the_word_that_deletes_everything_is_never_built(self):
        for word in ("all", "ALL", " all "):
            with self.assertRaises(ValueError):
                wire.delete_body(word)

    def test_only_known_words(self):
        for word in ("reset", "format", "factory", "update", "power off", "all", "", "Loop Mode"):
            with self.assertRaises(ValueError, msg=word):
                wire.param_body(word)
        for word in wire.WORDS:
            self.assertEqual(len(wire.param_body(word)), 258 + len(word))

    def test_broken_packets_are_noticed(self):
        good = wire.packet(7, 9, b"\x03\0\0\0")
        for i in range(len(good)):
            if i in (4, 5):     # the version is only covered by the checksum
                continue
            with self.assertRaises(wire.BadPacket, msg=f"byte {i}"):
                wire.check(good[:i] + bytes([good[i] ^ 1]) + good[i + 1:])


class Talking(unittest.TestCase):
    DATA = bytes(range(256)) * 100      # 25600 bytes: 5 chunks, the last one short

    def theirs_are_safe(self, pretend):
        self.assertFalse(pretend.wiped)
        for name, data in THEIRS.items():
            self.assertEqual(pretend.files.get(name), data)

    def test_send_and_delete(self):
        with Pretend() as p, ball_at(p) as b:
            b.heartbeat()
            steps = []
            self.assertEqual(b.send_file("image_1.jpg", self.DATA, 1, lambda *s: steps.append(s)), 42)
            self.assertEqual(p.files["image_1.jpg"], self.DATA)
            self.assertEqual(steps[-1], (5, 5))
            b.delete("image_1.jpg")
            self.assertEqual(p.files, THEIRS)
            self.assertEqual(p.complaints, [])

    def test_sizes_around_a_chunk(self):
        with Pretend() as p, ball_at(p) as b:
            for size in (1, 6143, 6144, 6145, 12288):
                b.send_file(f"{size}.jpg", b"z" * size, 1)
                self.assertEqual(len(p.files[f"{size}.jpg"]), size)
            self.assertEqual(p.complaints, [])

    def test_answers_in_pieces_and_old_answers(self):
        with Pretend(pieces=True, old_first=True) as p, ball_at(p) as b:
            b.send_file("a.jpg", self.DATA, 1)
            self.assertEqual(p.files["a.jpg"], self.DATA)

    def test_the_pretend_ball_ignores_a_wrong_checksum(self):
        with Pretend() as p, ball_at(p, .3) as b:
            raw = bytearray(wire.packet(wire.HEARTBEAT, 1))
            raw[14] ^= 1
            b.sock.sendall(raw)
            b.sock.settimeout(.3)
            with self.assertRaises(TimeoutError):
                b.sock.recv(1)
            self.assertEqual(p.complaints, ["wrong checksum in type 255"])

    def test_a_wrong_checksum_from_the_ball_stops_the_send(self):
        with Pretend(spoil_at=2) as p, ball_at(p) as b:
            with self.assertRaisesRegex(client.Lost, "checksum"):
                b.send_file("a.jpg", self.DATA, 1)
            self.assertNotIn("a.jpg", p.files)

    def test_connection_drops_in_the_middle(self):
        with Pretend(drop_at=3) as p, ball_at(p) as b:
            with self.assertRaisesRegex(client.Lost, "closed|broken"):
                b.send_file("a.jpg", self.DATA, 1)
            self.assertNotIn("a.jpg", p.files)
            self.theirs_are_safe(p)

    def test_no_answer(self):
        with Pretend(silent=True) as p, ball_at(p, .3) as b, self.assertRaisesRegex(client.Lost, "in time"):
            b.heartbeat()

    def test_errors_carry_code_and_text(self):
        with Pretend(room=100) as p, ball_at(p) as b:
            with self.assertRaises(client.BallError) as e:
                b.send_file("a.jpg", self.DATA, 1)
            self.assertEqual((e.exception.kind, e.exception.code, e.exception.text), (3, 5, "storage full"))
            self.theirs_are_safe(p)

    def test_the_ball_says_no_by_hanging_up(self):
        with Pretend() as p, ball_at(p) as b, self.assertRaisesRegex(client.Lost, "closed|broken"):
            b.delete("b.jpg")
        self.assertEqual(p.files, THEIRS)

    def test_commands(self):
        with Pretend() as p, ball_at(p) as b:
            self.assertEqual(b.param("battery show"), 0)
            self.assertEqual(p.commands, ["battery show"])

    def test_an_empty_ball_never_hears_loop_mode(self):
        """It crashes the real one. The pretend one would complain and hang up."""
        with Pretend() as p, ball_at(p) as b:
            p.files.clear()
            with self.assertRaisesRegex(ValueError, "empty"):
                b.param("loop mode")
            with self.assertRaisesRegex(ValueError, "empty"):
                b.param("loop mode", files=0)
            b.heartbeat()               # still there
            self.assertEqual((p.commands, p.complaints), ([], []))

    def test_numbers_wrap(self):
        with Pretend() as p, ball_at(p) as b:
            b.seq = 0xFFFE
            b.heartbeat()
            b.heartbeat()
            self.assertEqual(b.seq, 0)

    def test_nobody_there(self):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        with self.assertRaisesRegex(client.Lost, "no connection"):
            client.dial("127.0.0.1", port)

    def test_through_ssh(self):
        """A stand-in for `ssh -W host:port`, so that no other computer is needed."""
        with Pretend() as p, tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "ssh"
            fake.write_text(f"#!{sys.executable}\n" + '''
import os, socket, sys, threading
host, port = sys.argv[sys.argv.index("-W") + 1].split(":")
s = socket.create_connection((host, int(port)))
def back():
    while data := s.recv(65536): os.write(1, data)
threading.Thread(target=back, daemon=True).start()
while data := os.read(0, 65536): s.sendall(data)
''')
            fake.chmod(0o755)
            with mock.patch.dict(os.environ, PATH=f"{d}:{os.environ['PATH']}"):
                with client.Ball(*client.dial("127.0.0.1", p.port, via="other")) as b:
                    b.send_file("a.jpg", self.DATA, 1)
            self.assertEqual(p.files["a.jpg"], self.DATA)


class Commands(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.ledger = self.dir / "sent.json"
        env = mock.patch.dict(os.environ, BALL_LEDGER=str(self.ledger))
        env.start()
        self.addCleanup(env.stop)

    def ball(self, pretend, *words):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--host", "127.0.0.1", "--port", str(pretend.port), *words])
        return code, out.getvalue() + err.getvalue()

    def picture(self):
        path = self.dir / "test.png"
        subprocess.run(PNG + ["testsrc2=size=640x360", "-frames:v", "1", "-y", str(path)], check=True)
        return str(path)

    def test_one_picture_there_and_back(self):
        with Pretend() as p:
            code, text = self.ball(p, "show", self.picture())
            self.assertEqual(code, 0, text)
            name, = set(p.files) - set(THEIRS)
            self.assertRegex(name, r"^image_\d{17}\.jpg$")
            self.assertEqual(p.types[name], wire.IMAGE)
            sent = p.files[name]
            self.assertEqual(sent[:2] + sent[-2:], b"\xff\xd8\xff\xd9")
            at = sent.index(b"\xff\xc0")        # plain (not progressive) JPEG, 480 x 480, 3 colours at full resolution
            self.assertEqual(struct.unpack_from(">HBHHB", sent, at + 2), (17, 8, 480, 480, 3))
            self.assertEqual([sent[at + 11 + 3 * i] for i in range(3)], [0x11] * 3)     # as the app writes it
            self.assertIn("test.png", self.ball(p, "list")[1])
            self.assertEqual(self.ball(p, "delete", "1")[0], 0)
            self.assertEqual(p.files, THEIRS)
            self.assertIn("Nothing", self.ball(p, "list")[1])
            self.assertEqual(p.complaints, [])

    def test_a_clip_is_made_as_the_app_makes_it(self):
        path = self.dir / "c.gif"
        subprocess.run(PNG + ["testsrc2=size=320x200:rate=10:duration=1", "-y", str(path)], check=True)
        with Pretend() as p:
            self.assertEqual(self.ball(p, "show", str(path))[0], 0)
            name, = set(p.files) - set(THEIRS)
            self.assertEqual(p.types[name], wire.VIDEO)
            (self.dir / name).write_bytes(p.files[name])
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,profile,width,height,pix_fmt",
                              "-of", "csv=p=0", str(self.dir / name)], capture_output=True, text=True).stdout.strip()
        self.assertEqual(out, "h264,Main,480,480,yuv420p")

    def test_a_finished_film_goes_as_it_is(self):
        film = HERE.parent / "films/idle.mp4"
        loud = self.dir / "loud.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-i", film, "-f", "lavfi", "-i", "sine", "-shortest", "-c:v", "copy", "-c:a", "aac", loud],
                       check=True)
        with Pretend() as p:
            self.assertEqual(self.ball(p, "show", str(film))[0], 0)
            self.assertEqual(self.ball(p, "show", str(loud), "--sound")[0], 0)
            sent = [p.files[n] for n in p.files if n not in THEIRS]
            self.assertEqual(sent, [film.read_bytes(), loud.read_bytes()])
            self.assertEqual(p.complaints, [])
        self.assertFalse(media.finished(loud, sound=False))         # nobody asked for its sound: made anew, silent

    def test_only_own_files_are_deleted(self):
        theirs = next(iter(THEIRS))
        with Pretend() as p:
            for words in (["1"], [theirs], ["all"], ["all", "--any"], ["1", "--any"], ["ALL", "--any"]):
                self.assertEqual(self.ball(p, "delete", *words)[0], 2, words)
            self.assertEqual(p.files, THEIRS)
            self.assertFalse(p.wiped)
            self.assertEqual(self.ball(p, "delete", theirs, "--any")[0], 0)
            self.assertNotIn(theirs, p.files)

    def test_a_broken_send_is_remembered(self):
        with Pretend(drop_at=1) as p:
            code, text = self.ball(p, "show", self.picture())
            self.assertEqual(code, 1)
            self.assertIn("ball delete 1", text)
            self.assertEqual(self.ball(p, "mode", "loop")[0], 2)    # a broken send is no file to loop through
            self.assertEqual(Ledger(self.ledger).rows[0]["state"], "unfinished")
            self.assertEqual(p.files, THEIRS)

    def test_a_full_ball(self):
        with Pretend(room=100) as p:
            code, text = self.ball(p, "show", self.picture())
            self.assertEqual((code, p.files), (1, THEIRS))
            self.assertIn("storage full", text)

    def test_own_limit(self):
        with Pretend() as p, mock.patch.object(files, "BUDGET", 1000):
            self.assertEqual(self.ball(p, "show", self.picture())[0], 2)
            self.assertEqual(p.files, THEIRS)

    def test_status_brightness_volume(self):
        with Pretend() as p:
            self.assertIn("answers after", self.ball(p, "status")[1])
            self.assertEqual(p.commands, [])
            self.ball(p, "bright", "+")
            self.ball(p, "bright", "-")
            self.ball(p, "volume", "+")
            self.ball(p, "volume", "-")
            self.assertEqual(p.commands, ["brightness +", "brightness -", "volume +", "volume -"])

    def test_loop_mode_needs_a_file(self):
        """Never on an empty ball: that crashes the real one, and its Wi-Fi goes off."""
        with Pretend() as p:
            p.files.clear()
            code, text = self.ball(p, "mode", "loop")
            self.assertEqual((code, p.connections), (2, 0), text)   # refused before there is a connection
            self.assertEqual(self.ball(p, "mode", "switch")[0], 0)
            self.assertEqual(self.ball(p, "show", self.picture())[0], 0)
            self.assertEqual(self.ball(p, "mode", "loop")[0], 0)
            self.assertEqual(self.ball(p, "delete", "1")[0], 0)
            self.assertEqual(self.ball(p, "mode", "loop")[0], 2)
            self.assertEqual((p.commands, p.complaints), (["mode switch", "loop mode"], []))

    def test_the_ball_was_emptied_with_the_app(self):
        with Pretend() as p:
            for _ in range(2):
                self.assertEqual(self.ball(p, "show", self.picture())[0], 0)
            p.files.clear()
            code, text = self.ball(p, "delete", "1")
            self.assertEqual(code, 1)
            self.assertIn("ball forget 1", text)
            before = p.connections
            self.assertEqual(self.ball(p, "forget", "1")[0], 0)
            self.assertEqual(self.ball(p, "forget", "1")[0], 2)
            self.assertEqual(self.ball(p, "forget", "all")[0], 0)
            self.assertIn("Nothing", self.ball(p, "list")[1])
            self.assertEqual(self.ball(p, "mode", "loop")[0], 2)
            self.assertEqual(p.connections, before)                 # `forget` talks to nobody

    def test_faces_are_loops(self):
        for state in faces.STATES:
            self.assertEqual(faces.face(state, 0).raw(), faces.face(state, 1).raw(), state)
        with Pretend() as p:
            self.assertEqual(self.ball(p, "face", "speaking")[0], 0)
            self.assertEqual(self.ball(p, "face", "calm", "--still")[0], 0)
            self.assertEqual(len(p.files), len(THEIRS) + 2)

    def test_the_clock_replaces_its_own_dial(self):
        begin = time.time()

        class Fast:         # one real second is a minute, and after three minutes somebody presses Ctrl-C
            monotonic, localtime, strftime = time.monotonic, time.localtime, time.strftime

            @staticmethod
            def time():
                return begin + (time.time() - begin) * 60

            @staticmethod
            def sleep(_):
                time.sleep(.02)
                if Fast.time() - begin > 200:
                    raise KeyboardInterrupt

        with Pretend() as p, mock.patch.object(cli, "time", Fast):
            self.assertEqual(self.ball(p, "clock")[0], 130)
            self.assertEqual(len(p.files), len(THEIRS) + 1)
            self.assertEqual(p.complaints, [])
        states = [r["state"] for r in Ledger(self.ledger).rows]
        self.assertGreaterEqual(len(states), 3)
        self.assertEqual(states, ["deleted"] * (len(states) - 1) + ["on the ball"])

    def test_save_sends_nothing(self):
        with Pretend() as p:
            out = self.dir / "clock.jpg"
            self.assertEqual(self.ball(p, "clock", "--save", str(out))[0], 0)
            self.assertEqual(out.read_bytes()[:2], b"\xff\xd8")
            self.assertEqual(p.files, THEIRS)

    def test_no_picture(self):
        bad = self.dir / "x.jpg"
        bad.write_text("not a picture")
        with Pretend() as p:
            self.assertEqual(self.ball(p, "show", str(bad))[0], 1)
            self.assertEqual(self.ball(p, "show", str(self.dir / "nothing.jpg"))[0], 2)
            self.assertEqual(p.files, THEIRS)


if __name__ == "__main__":
    unittest.main()
