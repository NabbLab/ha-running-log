"""Reproduce the neutral local HACS icon; no external assets or dependencies."""
import struct
from pathlib import Path
import zlib

SIZE = 256
ROWS = bytearray()
for y in range(SIZE):
    ROWS.append(0)
    for x in range(SIZE):
        radius = ((x - 127.5) ** 2 + (y - 127.5) ** 2) ** 0.5
        track = any(abs(radius - lane) <= 2 for lane in (61, 77, 93))
        dot = (x - 128) ** 2 + (y - 35) ** 2 <= 9 ** 2
        if radius > 115:
            pixel = (0, 0, 0, 0)
        elif dot:
            pixel = (109, 231, 185, 255)
        elif track:
            pixel = (194, 223, 255, 255)
        else:
            pixel = (25, 52, 85, 255)
        ROWS.extend(pixel)


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(ROWS, 9)) + chunk(b"IEND", b""))
Path(__file__).with_name("icon.png").write_bytes(png)
