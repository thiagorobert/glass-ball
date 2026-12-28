"""One connection to the ball: ask, wait for the answer with the same number, go on."""
import socket
import struct
import subprocess
import time

from . import wire

HOST, PORT = "192.168.169.1", 10023
WAIT, WAIT_PARAM = 10.0, 15.0       # seconds, as the maker's app waits
HEARTBEAT_EVERY = 30.0


class BallError(Exception):
    """The ball said no."""

    def __init__(self, kind, code, text):
        super().__init__(f"the ball refused command {kind}: error {code} {text!r}")
        self.kind, self.code, self.text = kind, code, text


class Lost(Exception):
    """No connection, no answer, or a broken answer."""


def dial(host=HOST, port=PORT, via=None, timeout=5.0):
    """-> (socket, helper process or None). `via` is an ssh host that can reach the ball."""
    if not via:
        try:
            sock = socket.create_connection((host, port), timeout)
        except OSError as e:
            raise Lost(f"no connection to {host}:{port}: {e}") from None
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return sock, None
    ours, theirs = socket.socketpair()
    helper = subprocess.Popen(
        ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={int(timeout)}", "-W", f"{host}:{port}", "--", via],
        stdin=theirs, stdout=theirs)
    theirs.close()
    return ours, helper


class Ball:
    def __init__(self, sock, helper=None, wait=WAIT, wait_param=WAIT_PARAM):
        self.sock, self.helper = sock, helper
        self.wait, self.wait_param = wait, wait_param
        self.seq = 0
        self.last = time.monotonic()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.sock.close()
        if self.helper:
            self.helper.terminate()
            self.helper.wait()
            self.helper = None

    def _read(self, count, deadline):
        got = bytearray()
        while len(got) < count:
            left = deadline - time.monotonic()
            if left <= 0:
                raise Lost("no answer in time")
            self.sock.settimeout(left)
            try:
                part = self.sock.recv(count - len(got))
            except TimeoutError:
                raise Lost("no answer in time") from None
            except OSError as e:
                raise Lost(f"connection broken: {e}") from None
            if not part:
                raise Lost("the ball closed the connection")
            got += part
        return bytes(got)

    def _ask(self, kind, body=b"", wait=None):
        """Sends one packet and returns (type, body) of the answer with the same number."""
        self.seq = (self.seq + 1) & 0xFFFF
        deadline = time.monotonic() + (wait or self.wait)
        try:
            self.sock.settimeout(wait or self.wait)
            self.sock.sendall(wire.packet(kind, self.seq, body))
        except OSError as e:
            raise Lost(f"connection broken: {e}") from None
        while True:
            head = self._read(wire.HEADER.size, deadline)
            try:
                _, total, _, _ = wire.parse_header(head)
                got, seq, answer = wire.check(head + self._read(total - len(head), deadline))
            except wire.BadPacket as e:
                raise Lost(f"broken answer: {e}") from None
            if seq == self.seq:
                self.last = time.monotonic()
                return got, answer
            # an answer to something older: skip it

    def _command(self, kind, body, wait=None):
        """A command that is answered with success (7) or error (8). -> data of the success."""
        got, answer = self._ask(kind, body, wait)
        try:
            if got == wire.ERROR:
                raise BallError(*wire.parse_error(answer))
            if got != wire.OK:
                raise Lost(f"unexpected answer of type {got}")
            about, data = wire.parse_ok(answer)
        except wire.BadPacket as e:
            raise Lost(f"broken answer: {e}") from None
        if about != kind:
            raise Lost(f"the answer is about command {about}, not {kind}")
        return data

    def heartbeat(self):
        """-> milliseconds until the answer"""
        start = time.monotonic()
        got, _ = self._ask(wire.HEARTBEAT)
        if got != wire.HEARTBEAT:
            raise Lost(f"unexpected answer of type {got}")
        return (time.monotonic() - start) * 1000

    def keep_awake(self):
        if time.monotonic() - self.last >= HEARTBEAT_EVERY:
            self.heartbeat()

    def send_file(self, name, data, file_type, progress=None):
        """-> the file ID that the ball gave"""
        if not data:
            raise ValueError("the file is empty")
        answer = self._command(wire.SEND_FILE, wire.send_file_body(name, data, file_type))
        if len(answer) < 4:
            raise Lost("the ball gave no file ID")
        file_id = struct.unpack_from("<I", answer)[0]
        count = -(-len(data) // wire.CHUNK)
        for i in range(count):
            part = data[i * wire.CHUNK:(i + 1) * wire.CHUNK]
            self._command(wire.CONTENT, wire.content_body(file_id, i, part))
            if progress:
                progress(i + 1, count)
        return file_id

    def delete(self, name):
        self._command(wire.DELETE, wire.delete_body(name))

    def param(self, command, files=0):
        """One of wire.WORDS. -> the number in the answer, if there is one.
        files: how many files are known to be on the ball. It crashes when it is to loop through none, so that is refused."""
        if command == wire.LOOP and files < 1:
            raise ValueError("no file is known to be on the ball; `loop mode` would crash an empty one")
        time.sleep(0.1)             # the app waits this long first
        data = self._command(wire.PARAM, wire.param_body(command), self.wait_param)
        return struct.unpack_from("<I", data)[0] if len(data) >= 4 else None
