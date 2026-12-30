"""The size of an image, and which images no AI model takes."""

import struct
import zlib

import pytest

from orylunex.attachments.images import MAX_IMAGE_SIZE, image_size
from orylunex.core.errors import InvalidError


def png(width, height, end=True):
    def chunk(kind, body):
        return struct.pack(">I4s", len(body), kind) + body + struct.pack(">I", zlib.crc32(kind + body))

    head = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    return head + chunk(b"IDAT", b"abc") + (chunk(b"IEND", b"") if end else b"")


def jpeg(width, height, marker=0xC0):
    app = b"\xff\xe0" + struct.pack(">H", 6) + b"\xff\xc0ab"  # looks like a size, and is none
    tables = b"\xff\xff\xc4" + struct.pack(">H", 3) + b"x"  # a marker may be filled up with 0xFF
    size = bytes([0xFF, marker]) + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"abc"
    return b"\xff\xd8" + app + b"\xff\x01" + tables + size + b"\xff\xda\0\x02data\xff\xd9"


PICTURE = b"\x2c\0\0\0\0\1\0\1\0\x80" + b"rgbRGB" + b"\x02\x02\x4c\x01\0"


def gif(width, height):
    colors = b"\x80\0\0" + b"rgbRGB"
    extension = b"\x21\xf9\x04\0\0\0\0\0"
    return b"GIF89a" + struct.pack("<HH", width, height) + colors + extension + PICTURE + b";"


def webp(kind, body):
    return riff(kind, body, b"")


def riff(kind, body, more):
    chunk = kind + struct.pack("<I", len(body)) + body + more
    return b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"WEBP" + chunk


def lossy(width, height):
    return webp(b"VP8 ", b"\0\0\0\x9d\x01\x2a" + struct.pack("<HH", width, height))


def lossless(width, height):
    return webp(b"VP8L", b"\x2f" + struct.pack("<I", (width - 1) | (height - 1) << 14))


def extended(width, height):
    size = b"\0" * 4 + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return riff(b"VP8X", size, b"ICCP\1\0\0\0x\0VP8 \2\0\0\0ab")  # a chunk of odd length is filled up


KINDS = [
    ("image/png", png),
    ("image/jpeg", jpeg),
    ("image/jpeg", lambda w, h: jpeg(w, h, marker=0xC2)),
    ("image/gif", gif),
    ("image/webp", lossy),
    ("image/webp", lossless),
    ("image/webp", extended),
]


@pytest.mark.parametrize(("kind", "made"), KINDS)
def test_the_size_is_read(kind, made):
    assert image_size(kind, made(1920, 1080)) == (1920, 1080)
    assert image_size(kind, made(1, 8000)) == (1, 8000)
    with pytest.raises(InvalidError, match="The image is 8001 x 20 pixels: at most 8,000 on a side"):
        image_size(kind, made(8001, 20))


@pytest.mark.parametrize(
    ("kind", "data"),
    [
        ("image/png", png(2, 2, end=False)),
        ("image/png", png(2, 2)[:-1]),
        ("image/png", png(0, 2)),
        ("image/png", png(2, 2).replace(b"abc", b"abd")),
        ("image/png", png(2, 2)[:33] + png(2, 2)[-12:]),
        ("image/png", png(2, 2)[:8] + png(2, 2)[33:]),
        ("image/jpeg", jpeg(2, 0)),
        ("image/jpeg", b"\xff\xd8\xff"),
        ("image/jpeg", b"\xff\xd8\xff\xda\0\x02"),
        ("image/jpeg", b"\xff\xd8\xff\xe0\0\x02nothing"),
        ("image/jpeg", jpeg(2, 2)[:-2]),
        ("image/jpeg", jpeg(2, 2)[: jpeg(2, 2).index(b"\xff\xda")]),
        ("image/gif", b"GIF89a\1"),
        ("image/gif", gif(2, 2)[:13]),
        ("image/gif", gif(2, 2)[:-4]),
        ("image/gif", gif(2, 2).replace(PICTURE, b"")),
        ("image/webp", riff(b"VP8X", b"\0" * 10, b"")),
        ("image/webp", riff(b"VP8X", b"\0" * 10, b"ICCP\1\0\0\0x\0")),
        ("image/webp", lossy(2, 2)[:-1]),
        ("image/webp", webp(b"VP8X", b"\0" * 5)),
        ("image/webp", webp(b"VP8L", b"")),
        ("image/webp", webp(b"ELSE", b"\0" * 20)),
    ],
)
def test_a_damaged_image_is_refused(kind, data):
    with pytest.raises(InvalidError, match=r"^The image is damaged$"):
        image_size(kind, data)


def test_an_image_over_the_limit_is_refused():
    with pytest.raises(InvalidError, match="larger than 7 MB"):
        image_size("image/gif", gif(2, 2) + b"\0" * MAX_IMAGE_SIZE)
