"""Small sound and video files, with just the parts that tell them apart."""

import struct


def element(kind: str, content: bytes, size: int | None = None) -> bytes:
    """An element of a WebM file. Its size takes 8 bytes; `size` -1: unknown, as in a file written while recorded."""
    length = b"\x01" + b"\xff" * 7 if size == -1 else (1 << 56 | len(content)).to_bytes(8)
    return bytes.fromhex(kind) + length + content


def webm(*tracks: int, doc_type: bytes = b"webm", size: int | None = None) -> bytes:
    entries = b"".join(element("ae", element("d7", b"\x01") + element("83", bytes([t]))) for t in tracks)
    segment = element("1549a966", b"about") + element("1654ae6b", entries) + element("1f43b675", b"sound", size)
    return element("1a45dfa3", element("4282", doc_type)) + element("18538067", segment, size)


def box(kind: bytes, content: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(content), kind) + content


def m4a(*tracks: bytes, before: bytes = b"") -> bytes:
    def track(kind: bytes) -> bytes:
        return box(b"trak", box(b"tkhd") + box(b"mdia", box(b"hdlr", bytes(8) + kind + bytes(12))))

    return box(b"ftyp", b"M4A \0\0\0\0") + before + box(b"moov", box(b"mvhd") + b"".join(map(track, tracks)))


def page(content: bytes, first: bool = True) -> bytes:
    sizes = bytes([255] * (len(content) // 255) + [len(content) % 255])
    return b"OggS\0" + bytes([2 if first else 0]) + bytes(20) + bytes([len(sizes)]) + sizes + content


def ogg(*streams: bytes) -> bytes:
    return b"".join(map(page, streams)) + page(b"sound" * 100, first=False)


OPUS, THEORA, SKELETON = b"OpusHead\x01", b"\x80theora\x03", b"fishead\0\x03"
FRAME = b"\xff\xfb\x90\x00" + bytes(413)  # MPEG 1 layer III, 128 kbit/s, 44100 Hz
MP3 = FRAME * 3
WAV = b"RIFF\x24\0\0\0WAVEfmt " + bytes(20)
WEBM = webm(2)
