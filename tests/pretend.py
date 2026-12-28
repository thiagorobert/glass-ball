#!/usr/bin/env python3
"""A pretend ball: speaks the protocol of docs/protocol.md and is strict about it.

Written from those notes, with its own packing and its own CRC, NOT with ballkit, so that a mistake there is not simply
repeated here. Where the real ball was seen to do something odd, this one does it too ("real" below).

  python3 tests/pretend.py [port]      runs until Ctrl-C and tells what arrives
"""
import socket
import struct
import sys
import threading
import time
import zlib

THEIRS = {"image_20250101120000000.jpg": b"a photo", "video_20250101120500000.mp4": b"a clip"}       # not sent by this tool


def crc_slow(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def build(kind, seq, body=b"", spoil=False):
    raw = bytearray(struct.pack("<IHHIHH", 0x43434350, 256, kind, 16 + len(body), seq, 0) + body)
    raw[14:16] = struct.pack("<H", crc_slow(raw) ^ (0x55 if spoil else 0))
    return bytes(raw)


class Pretend:
    """faults: drop_at=N (hang up when chunk N arrives), spoil_at=N (wrong checksum in the answer to chunk N),
    refuse_at=N (error for chunk N), silent=True (never answer), pieces=True (answers in single bytes),
    room=N (bytes that still fit; how the real one says that it is full is not known), delay=S (seconds before each answer), old_first=True (a stale answer first)"""

    def __init__(self, port=0, log=None, **faults):
        self.files = dict(THEIRS)
        self.types = {}
        self.commands, self.complaints, self.beats = [], [], 0
        self.wiped = self.emptied = False       # by "all" | by deleting the last file
        self.half, self.open, self.connections = None, None, 0
        self.faults, self.log = faults, log
        self.next_id = 41
        self.server = socket.create_server(("127.0.0.1", port))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.server.close()

    def _serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            other = self.open
            if other:               # real: a second connection ends both
                self._complain("second connection")
                for c in (other, conn):
                    try:
                        c.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                conn.close()
                continue
            self.open, self.connections = conn, self.connections + 1
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        with conn:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                self._talk(conn)
            except (OSError, EOFError):
                pass
            self.half = None        # a guess: a half file does not survive the connection
            self.open = None

    @staticmethod
    def _exactly(conn, count):
        got = b""
        while len(got) < count:
            part = conn.recv(count - len(got))
            if not part:
                raise EOFError
            got += part
        return got

    def _complain(self, text):
        self.complaints.append(text)
        if self.log:
            self.log("COMPLAINT " + text)

    def _talk(self, conn):
        last = 0
        while True:
            head = self._exactly(conn, 16)
            magic, version, kind, total, seq, crc = struct.unpack("<IHHIHH", head)
            if magic != 0x43434350 or version != 256 or not 16 <= total <= 16 + 12 + 6144:
                self._complain(f"bad header {head.hex()}")
                return              # the place in the stream is lost: hang up
            body = self._exactly(conn, total - 16)
            if crc_slow(head[:14] + b"\0\0" + body) != crc:
                self._complain(f"wrong checksum in type {kind}")
                continue            # a guess: it drops such packets without a word
            if seq != last + 1:
                self._complain(f"sequence {seq} after {last}")
            last = seq
            if self.faults.get("silent"):
                continue
            answer = self._answer(kind, seq, body)
            if answer is None:
                return
            if self.log:
                self.log(f"type {kind} seq {seq} body {len(body)} -> type {answer[6]}")
            time.sleep(self.faults.get("delay", 0))
            if self.faults.get("old_first"):
                conn.sendall(build(7, seq - 1 & 0xFFFF, struct.pack("<HH", kind, 0)))
            if self.faults.get("pieces"):
                for i in range(len(answer)):
                    conn.sendall(answer[i:i + 1])
            else:
                conn.sendall(answer)

    def _ok(self, kind, seq, data=b""):
        return build(7, seq, struct.pack("<HH", kind, len(data)) + data)

    def _no(self, kind, seq, code, text):
        self._complain(f"type {kind}: {text}")
        return build(8, seq, struct.pack("<HHH", kind, code, len(text)) + text.encode())

    def _answer(self, kind, seq, body):
        if kind == 0xFF:
            self.beats += 1
            return build(0xFF, seq, body) if not body else self._no(kind, seq, 1, "heartbeat with a body")
        if kind == 3:
            return self._begin(seq, body)
        if kind == 5:
            return self._chunk(seq, body)
        if kind == 9:
            size = struct.unpack_from("<H", body)[0]
            name = body[2:2 + size].decode()
            if len(body) != size + 8 or any(body[2 + size:]):
                return self._no(kind, seq, 1, "malformed delete")
            if name == "all":
                self.files.clear()
                self.wiped = True
                return self._ok(kind, seq)
            if name not in self.files:                              # real: it hangs up
                return self._complain("delete of a file that isn't there")
            del self.files[name]
            self.emptied |= not self.files
            return self._ok(kind, seq)
        if kind == 10:
            size = struct.unpack_from("<H", body, 256)[0]
            word = body[258:]
            if len(word) != size or body[:256] != word + bytes(256 - size):
                return self._no(kind, seq, 1, "malformed command")
            if word not in (b"brightness +", b"brightness -", b"volume +", b"volume -", b"battery show", b"loop mode", b"mode switch"):
                return self._complain("unknown word")               # real: it hangs up
            self.commands.append(word.decode())
            if word == b"loop mode" and not self.files:             # real: it hangs up, and its Wi-Fi goes off
                self._complain("loop mode without a film")
                return None
            return self._ok(kind, seq, struct.pack("<I", 0))
        return self._no(kind, seq, 1, "unknown type")

    def _begin(self, seq, body):
        size = struct.unpack_from("<H", body)[0]
        if len(body) != 2 + size + 14 or not 0 < size <= 255:
            return self._no(3, seq, 1, "malformed send")
        name = body[2:2 + size].decode()
        length, ftype, crc = struct.unpack_from("<QHI", body, 2 + size)
        if self.half:
            return self._no(3, seq, 1, "another file is under way")
        if ftype not in (1, 2, 3, 4) or not length:
            return self._no(3, seq, 1, "bad type or length")
        if length > self.faults.get("room", 1 << 27):
            return self._no(3, seq, 5, "storage full")
        self.next_id += 1
        self.half = [self.next_id, name, length, ftype, crc, b"", 0]
        return self._ok(3, seq, struct.pack("<I", self.next_id))

    def _chunk(self, seq, body):
        file_id, index, size = struct.unpack_from("<III", body)
        part = body[12:]
        half = self.half
        if index == self.faults.get("drop_at"):
            return None
        if index == self.faults.get("refuse_at"):
            return self._no(5, seq, 6, "write error")
        if not half or half[0] != file_id or half[6] != index or size != len(part):
            return self._no(5, seq, 1, "wrong chunk")
        if size != min(6144, half[2] - len(half[5])):
            return self._no(5, seq, 1, "wrong chunk size")
        half[5] += part
        half[6] += 1
        if len(half[5]) == half[2]:
            self.half = None
            if zlib.crc32(half[5]) != half[4]:
                return self._no(5, seq, 2, "file checksum mismatch")
            self.files[half[1]], self.types[half[1]] = half[5], half[3]
        answer = self._ok(5, seq)
        if index == self.faults.get("spoil_at"):
            answer = answer[:14] + bytes([answer[14] ^ 0x55]) + answer[15:]
        return answer


if __name__ == "__main__":
    ball = Pretend(int(sys.argv[1]) if len(sys.argv) > 1 else 10023, log=lambda t: print(t, flush=True))
    print(f"pretend ball on 127.0.0.1:{ball.port}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
