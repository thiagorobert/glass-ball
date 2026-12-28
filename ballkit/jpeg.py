"""A plain JPEG in the one shape that is known to work: baseline, every colour at full resolution (1x1), quality 90, the tables
from the standard. ffmpeg can't write that shape (it says 1x2 for full colour), hence this small encoder.
"""
import math
import struct

ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21,
          28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61,
          54, 47, 55, 62, 63]
LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51,
        87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120,
        101, 72, 92, 95, 98, 112, 100, 103, 99]
CHROMA = [17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99, 24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99,
          99, 99, 99, 99] + [99] * 32
# Huffman tables of the standard (annex K): how many codes of each length, then the symbols
DC_Y = bytes.fromhex("00010501010101010100000000000000" "000102030405060708090a0b")
DC_C = bytes.fromhex("00030101010101010101010000000000" "000102030405060708090a0b")
AC_Y = bytes.fromhex(
    "0002010303020403050504040000017d"
    "01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a"
    "434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8"
    "a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa")
AC_C = bytes.fromhex(
    "00020102040403040705040400010277"
    "000102031104052131061241510761711322328108144291a1b1c109233352f0156272d10a162434e125f11718191a262728292a35363738"
    "393a434445464748494a535455565758595a636465666768696a737475767778797a82838485868788898a92939495969798999aa2a3a4a5"
    "a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8f9fa")


def _codes(table):
    out, code, at = {}, 0, 16
    for length in range(1, 17):
        for _ in range(table[length - 1]):
            out[table[at]] = (code, length)
            code, at = code + 1, at + 1
        code <<= 1
    return out


def _scaled(table, quality):
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    return [min(255, max(1, (v * scale + 50) // 100)) for v in table]


_K = [.5 * math.cos(i * math.pi / 16) for i in range(8)]


def _dct8(a, b, c, d, e, f, g, h):
    s0, s1, s2, s3, d0, d1, d2, d3 = a + h, b + g, c + f, d + e, a - h, b - g, c - f, d - e
    _, k1, k2, k3, k4, k5, k6, k7 = _K
    return (k4 * (s0 + s1 + s2 + s3), k1 * d0 + k3 * d1 + k5 * d2 + k7 * d3, k2 * (s0 - s3) + k6 * (s1 - s2),
            k3 * d0 - k7 * d1 - k1 * d2 - k5 * d3, k4 * (s0 - s1 - s2 + s3), k5 * d0 - k1 * d1 + k7 * d2 + k3 * d3,
            k6 * (s0 - s3) - k2 * (s1 - s2), k7 * d0 - k5 * d1 + k3 * d2 - k1 * d3)


def _block(samples, table):
    """64 bytes -> 64 quantized values in zigzag order"""
    if samples.count(samples[0]) == 64:
        return (round((samples[0] - 128) * 8 / table[0]),) + (0,) * 63
    rows = [_dct8(*[v - 128 for v in samples[i:i + 8]]) for i in range(0, 64, 8)]
    columns = [_dct8(*column) for column in zip(*rows)]
    return tuple(round(columns[z & 7][z >> 3] / table[z]) for z in ZIGZAG)


def _bits(value):
    """-> (how many bits, the bits) as JPEG writes a number"""
    size = abs(value).bit_length()
    return size, value if value >= 0 else value + (1 << size) - 1


def _ac_bits(values, codes):
    """The 63 values after the first as one string of 0 and 1."""
    out, zeros = [], 0
    last = max((i for i in range(63, 0, -1) if values[i]), default=0)
    for v in values[1:last + 1]:
        if not v:
            zeros += 1
            continue
        while zeros > 15:
            out.append("{:0{}b}".format(*codes[0xF0]))
            zeros -= 16
        size, bits = _bits(v)
        out.append("{:0{}b}".format(*codes[zeros << 4 | size]) + f"{bits:0{size}b}")
        zeros = 0
    if last < 63:
        out.append("{:0{}b}".format(*codes[0]))
    return "".join(out)


def _segment(marker, body):
    return struct.pack(">BBH", 0xFF, marker, len(body) + 2) + body


def encode(planes, width, height, quality=90):
    """planes: Y, Cb, Cr (full range, width x height bytes each); both sides divisible by 8."""
    if width % 8 or height % 8 or any(len(p) != width * height for p in planes):
        raise ValueError("wrong size")
    tables = [_scaled(LUMA, quality), _scaled(CHROMA, quality)]
    codes = [(_codes(DC_Y), _codes(AC_Y)), (_codes(DC_C), _codes(AC_C))]
    before, known, out = [0, 0, 0], [{}, {}], []
    for y in range(0, height, 8):
        for x in range(0, width, 8):
            for c, plane in enumerate(planes):
                k = 1 if c else 0
                samples = b"".join([plane[r * width + x:r * width + x + 8] for r in range(y, y + 8)])
                if samples not in known[k]:
                    values = _block(samples, tables[k])
                    known[k][samples] = values[0], _ac_bits(values, codes[k][1])
                dc, ac = known[k][samples]
                size, bits = _bits(dc - before[c])
                before[c] = dc
                out.append("{:0{}b}".format(*codes[k][0][size]) + (f"{bits:0{size}b}" if size else "") + ac)
    stream = "".join(out)
    stream += "1" * (-len(stream) % 8)
    scan = int(stream, 2).to_bytes(len(stream) // 8, "big").replace(b"\xff", b"\xff\0")
    return b"".join([
        b"\xff\xd8", _segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0"),
        _segment(0xDB, b"".join(bytes([i]) + bytes(t[z] for z in ZIGZAG) for i, t in enumerate(tables))),
        _segment(0xC0, struct.pack(">BHHB", 8, height, width, 3) + b"\1\x11\0" b"\2\x11\1" b"\3\x11\1"),
        _segment(0xC4, b"\x00" + DC_Y + b"\x10" + AC_Y + b"\x01" + DC_C + b"\x11" + AC_C),
        _segment(0xDA, b"\3" b"\1\0" b"\2\x11" b"\3\x11" b"\0\x3f\0"), scan, b"\xff\xd9"])
