"""Is this really a picture, and nothing else? Checked without handing the bytes to an image library."""

import struct
import zlib

MAX_SIDE = 4096
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # PNG colour type -> bytes per pixel at 8 bits
# Chunks that only describe colours, with the lengths they may have. Text, eXIf and iCCP can carry private data.
CHUNKS = {
    b"PLTE": range(3, 769, 3), b"tRNS": range(1, 257), b"gAMA": (4,), b"cHRM": (32,), b"sRGB": (1,),
    b"sBIT": range(1, 5), b"pHYs": (9,), b"bKGD": (1, 2, 6),
}  # fmt: skip


def size(data: bytes) -> tuple[int, int]:
    """(width, height) of a sound PNG. Anything else is a ValueError that says why."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("is not a PNG picture")
    at, seen, idat, header = 8, [], [], b""
    while not seen or seen[-1] != b"IEND":
        if len(data) < at + 12:
            raise ValueError("is cut off")
        (length,), kind = struct.unpack_from(">I", data, at), data[at + 4 : at + 8]
        body, end = data[at + 8 : at + 8 + length], at + 12 + length
        if len(data) < end:
            raise ValueError("is cut off")
        if zlib.crc32(kind + body) != int.from_bytes(data[end - 4 : end]):
            raise ValueError("is damaged (wrong checksum)")
        if (kind == b"IHDR") != (not seen) or kind in seen and not kind == seen[-1] == b"IDAT":
            raise ValueError("has its parts in the wrong order")
        if kind == b"IHDR" and length == 13:
            header = body
        elif kind == b"IDAT":
            idat.append(body)
        elif length not in CHUNKS.get(kind, (0,) if kind == b"IEND" else ()):
            raise ValueError(f"has a part that is not allowed: {kind.decode('latin-1')}; save it again without metadata")
        seen.append(kind)
        at = end
    if at != len(data):
        raise ValueError("has data after the end of the picture")

    width, height, depth, colour, *rest = struct.unpack(">IIBBBBB", header)
    if depth != 8 or colour not in CHANNELS or any(rest):
        raise ValueError("must be an 8-bit PNG without interlacing")
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise ValueError(f"is {width}x{height}; the limit is {MAX_SIDE} a side")
    if b"IDAT" not in seen:
        raise ValueError("has no pixel data")
    if colour == 3 and b"PLTE" not in seen[: seen.index(b"IDAT")]:
        raise ValueError("has no palette")
    row = 1 + width * CHANNELS[colour]
    unpack = zlib.decompressobj()
    try:
        pixels = unpack.decompress(b"".join(idat), row * height + 1)  # never unpacks more than it should hold
    except zlib.error:
        raise ValueError("has damaged pixel data") from None
    if len(pixels) != row * height or not unpack.eof or unpack.unused_data or max(pixels[::row]) > 4:
        raise ValueError("has pixel data that does not fit its size")
    return width, height
