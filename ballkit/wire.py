"""The packets (docs/protocol.md). No I/O in here."""
import binascii
import struct
import zlib

MAGIC = 0x43434350          # on the wire: 50 43 43 43
VERSION = 0x0100
HEADER = struct.Struct("<IHHIHH")   # magic, version, type, total length, sequence, crc16
CHUNK = 6144                # file bytes per content packet
MAX_PACKET = 1 << 20        # ours: anything longer in an answer is nonsense

SEND_FILE, CONTENT, STATUS, OK, ERROR, DELETE, PARAM, HEARTBEAT = 3, 5, 6, 7, 8, 9, 10, 0xFF
IMAGE, SOUND, GIF, VIDEO = 1, 2, 3, 4
# The only words this tool can send. The ball hangs up on others; words that reset, format, update or switch off are not in here on purpose.
LOOP = "loop mode"
WORDS = ("brightness +", "brightness -", "volume +", "volume -", "battery show", "mode switch", LOOP)


class BadPacket(Exception):
    """Something arrived that is not a valid packet."""


def crc16(data):
    """CRC-16, polynomial 0x1021, start 0, not reflected (XMODEM)."""
    return binascii.crc_hqx(data, 0)


def packet(kind, seq, body=b""):
    head = HEADER.pack(MAGIC, VERSION, kind, HEADER.size + len(body), seq, 0)
    return head[:14] + struct.pack("<H", crc16(head + body)) + body


def parse_header(head):
    """-> (type, total length, sequence, crc); raises BadPacket."""
    magic, _version, kind, total, seq, crc = HEADER.unpack(head)
    if magic != MAGIC:
        raise BadPacket(f"wrong magic number 0x{magic:08x}")
    if not HEADER.size <= total <= MAX_PACKET:
        raise BadPacket(f"impossible length {total}")
    return kind, total, seq, crc


def check(raw):
    """Checks one whole packet -> (type, sequence, body); raises BadPacket."""
    kind, total, seq, crc = parse_header(raw[:HEADER.size])
    if total != len(raw):
        raise BadPacket(f"length says {total}, got {len(raw)}")
    want = crc16(raw[:14] + b"\0\0" + raw[16:])
    if want != crc:
        raise BadPacket(f"checksum 0x{crc:04x}, expected 0x{want:04x}")
    return kind, seq, raw[HEADER.size:]


def _name(name):
    raw = name.encode()
    if not 0 < len(raw) <= 255:
        raise ValueError("a file name has 1 to 255 bytes")
    return struct.pack("<H", len(raw)) + raw


def send_file_body(name, data, file_type):
    return _name(name) + struct.pack("<QHI", len(data), file_type, zlib.crc32(data))


def content_body(file_id, index, part):
    return struct.pack("<III", file_id, index, len(part)) + part


def delete_body(name):
    # The word "all" deletes everything. This tool never builds that packet.
    if name.strip().lower() == "all":
        raise ValueError('the name "all" deletes every file on the ball; refused')
    return _name(name) + bytes(6)


def param_body(command):
    if command not in WORDS:
        raise ValueError(f"{command!r} is not one of the words this tool sends")
    raw = command.encode()
    return raw.ljust(256, b"\0") + struct.pack("<H", len(raw)) + raw


def parse_ok(body):
    """-> (type of the command that succeeded, its data)"""
    if len(body) < 4:
        raise BadPacket("success answer too short")
    kind, size = struct.unpack_from("<HH", body)
    if size > len(body) - 4:
        raise BadPacket("success answer shorter than it says")
    return kind, body[4:4 + size]


def parse_error(body):
    """-> (type of the command that failed, error code, text)"""
    if len(body) < 6:
        raise BadPacket("error answer too short")
    kind, code, size = struct.unpack_from("<HHH", body)
    return kind, code, body[6:6 + size].decode("utf-8", "replace")
