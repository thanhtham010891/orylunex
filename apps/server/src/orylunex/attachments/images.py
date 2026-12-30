"""The width and height of an image, and what can be seen of damage without decoding it: all of a PNG, the length of a
WebP, only the start of a JPEG or a GIF. An AI model refuses an image that is damaged or too large, and with it the
whole message, so each is checked before an agent gets it."""

import struct
import zlib

from orylunex.core.errors import InvalidError

MAX_IMAGE_SIZE = 7 * 1024 * 1024
"""The most bytes of an image an agent gets: a third more once written as text, which must stay under 10 MB."""
MAX_SIDE = 8_000  # pixels

_JPEG_SIZES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}  # the markers that begin with the size of the image
_JPEG_ALONE = frozenset({0x01, *range(0xD0, 0xD9)})  # those without a length


def _png(data: bytes) -> tuple[int, int]:
    size, at, shown = None, 8, False
    while True:
        length, kind = struct.unpack_from(">I4s", data, at)
        if at + 12 + length > len(data):
            raise ValueError("cut")
        checksum = struct.unpack_from(">I", data, at + 8 + length)[0]
        if zlib.crc32(memoryview(data)[at + 4 : at + 8 + length]) != checksum:
            raise ValueError("changed")
        if size is None:
            if kind != b"IHDR" or length != 13:
                raise ValueError("no header")
            size = struct.unpack_from(">II", data, at + 8)
        shown = shown or kind == b"IDAT"
        if kind == b"IEND":
            if not shown:
                raise ValueError("no image")
            return size[0], size[1]
        at += 12 + length


def _jpeg(data: bytes) -> tuple[int, int]:
    at = 2
    while True:
        if data[at] != 0xFF:
            raise ValueError("no marker")
        while data[at] == 0xFF:
            at += 1
        marker = data[at]
        at += 1
        if marker in _JPEG_ALONE:
            continue
        if marker in _JPEG_SIZES:
            height, width = struct.unpack_from(">HH", data, at + 3)
            return width, height
        if marker in (0xD9, 0xDA):  # the end, or the image itself
            raise ValueError("no size")
        at += struct.unpack_from(">H", data, at)[0]


def _gif(data: bytes) -> tuple[int, int]:
    width, height = struct.unpack_from("<HH", data, 6)
    return width, height


def _webp(data: bytes) -> tuple[int, int]:
    if struct.unpack_from("<I", data, 4)[0] + 8 > len(data):
        raise ValueError("cut")
    kind = data[12:16]
    if kind == b"VP8X":
        wide, high = data[24:27], data[27:30]
        if len(high) < 3:
            raise ValueError("cut")
        return int.from_bytes(wide, "little") + 1, int.from_bytes(high, "little") + 1
    if kind == b"VP8L" and data[20] == 0x2F:
        bits = struct.unpack_from("<I", data, 21)[0]
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        width, height = struct.unpack_from("<HH", data, 26)
        return width & 0x3FFF, height & 0x3FFF
    raise ValueError("no size")


_READERS = {"image/png": _png, "image/jpeg": _jpeg, "image/gif": _gif, "image/webp": _webp}


def image_size(content_type: str, data: bytes) -> tuple[int, int]:
    """The width and height in pixels, or an InvalidError when the image is damaged, or no model takes it."""
    if len(data) > MAX_IMAGE_SIZE:
        raise InvalidError(f"The image is larger than {MAX_IMAGE_SIZE // (1024 * 1024)} MB")
    try:
        width, height = _READERS[content_type](data)
    except (ValueError, IndexError, struct.error):
        raise InvalidError("The image is damaged") from None
    if not (width and height):
        raise InvalidError("The image is damaged")
    if max(width, height) > MAX_SIDE:
        raise InvalidError(f"The image is {width} x {height} pixels: at most {MAX_SIDE:,} on a side can be read")
    return width, height
