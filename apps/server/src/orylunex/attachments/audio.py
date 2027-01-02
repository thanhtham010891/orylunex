"""The type of a sound file, told from its bytes.

WebM, Ogg and MP4 files start the same whether they hold sound or a video, so the list of their tracks is read: a file
with a video track is no sound file.
"""

from collections.abc import Iterator

# extension -> content type
AUDIO_EXTENSIONS = {
    "webm": "audio/webm",
    "ogg": "audio/ogg",
    "m4a": "audio/mp4",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}

MAX_PARTS = 10_000
"""The most parts read of a file, at all its levels. A real one tells its tracks in far fewer."""

type Part = tuple[bytes, int, int]
"""A part of a file: its kind, and where its content starts and ends."""


class _DamagedError(ValueError):
    pass


class _Parts:
    """Counts the parts read of one file, so that none made of endless small ones keeps the server busy."""

    def __init__(self) -> None:
        self._left = MAX_PARTS

    def more(self) -> bool:
        self._left -= 1
        if self._left < 0:
            raise _DamagedError
        return True


def audio_type(data: bytes) -> str | None:
    """The content type of `data` if it is sound in one of the formats of AUDIO_EXTENSIONS, and only sound."""
    try:
        if data[:4] == b"RIFF":
            return "audio/wav" if data[8:12] == b"WAVE" else None
        if data[:4] == b"OggS":
            return "audio/ogg" if _ogg_is_sound(data) else None
        if data[:4] == _EBML:
            return "audio/webm" if _webm_is_sound(data) else None
        if data[4:8] == b"ftyp":
            return "audio/mp4" if _mp4_is_sound(data) else None
        return "audio/mpeg" if _is_mp3(data) else None
    except _DamagedError:
        return None


# ---------------- Ogg ----------------

_OGG_SOUND = (b"OpusHead", b"\x01vorbis", b"\x7fFLAC", b"Speex   ")
_OGG_INDEX = b"fishead\x00"  # a stream that only describes the others


def _ogg_is_sound(data: bytes) -> bool:
    """Each stream starts with a page that names its codec, and these pages come before all others."""
    at, sound, parts = 0, False, _Parts()
    while parts.more():
        if data[at : at + 4] != b"OggS" or len(data) < at + 27 or not data[at + 5] & 2:
            return sound
        sizes = data[at + 27 : at + 27 + data[at + 26]]
        content = at + 27 + len(sizes)
        if data.startswith(_OGG_SOUND, content):
            sound = True
        elif not data.startswith(_OGG_INDEX, content):
            return False
        at = content + sum(sizes)
    return False  # never reached: `more` ends the loop


# ---------------- WebM ----------------

_EBML, _DOC_TYPE = b"\x1a\x45\xdf\xa3", b"\x42\x82"
_SEGMENT, _TRACKS, _TRACK, _TRACK_TYPE = b"\x18\x53\x80\x67", b"\x16\x54\xae\x6b", b"\xae", b"\x83"
_WEBM_VIDEO, _WEBM_SOUND = b"\x01", b"\x02"


def _number_length(data: bytes, at: int, end: int) -> int:
    """How many bytes the number at `at` takes: one more than the zeros its first byte starts with."""
    length = 9 - data[at].bit_length() if at < end else 9
    if length > 8 or at + length > end:
        raise _DamagedError
    return length


def _elements(data: bytes, parts: _Parts, at: int, end: int) -> Iterator[Part]:
    while at < end and parts.more():
        content = at + _number_length(data, at, end)
        kind = data[at:content]
        length = _number_length(data, content, end)
        unknown = (1 << 7 * length) - 1  # the size of an element written while it was recorded: up to the end
        size = int.from_bytes(data[content : content + length]) & unknown
        content += length
        at = end if size == unknown else min(content + size, end)
        yield kind, content, at


def _inside(parts: Iterator[Part], kind: bytes) -> tuple[int, int]:
    """Where the content of the first part of a `kind` starts and ends."""
    for found, start, end in parts:
        if found == kind:
            return start, end
    raise _DamagedError


def _webm_is_sound(data: bytes) -> bool:
    parts = _Parts()
    header = _inside(_elements(data, parts, 0, len(data)), _EBML)
    start, end = _inside(_elements(data, parts, *header), _DOC_TYPE)
    if data[start:end].rstrip(b"\x00") != b"webm":
        return False
    segment = _inside(_elements(data, parts, header[1], len(data)), _SEGMENT)
    tracks = _inside(_elements(data, parts, *segment), _TRACKS)
    kinds = set()
    for kind, start, end in _elements(data, parts, *tracks):
        if kind == _TRACK:
            first, last = _inside(_elements(data, parts, start, end), _TRACK_TYPE)
            kinds.add(data[first:last].lstrip(b"\x00"))
    return _WEBM_SOUND in kinds and _WEBM_VIDEO not in kinds


# ---------------- MP4 ----------------


def _boxes(data: bytes, parts: _Parts, at: int, end: int) -> Iterator[Part]:
    while at + 8 <= end and parts.more():
        size, kind, content = int.from_bytes(data[at : at + 4]), data[at + 4 : at + 8], at + 8
        if size == 1:  # too large for 4 bytes
            size, content = int.from_bytes(data[at + 8 : at + 16]), at + 16
        elif size == 0:  # up to the end
            size = end - at
        if at + size < content:
            raise _DamagedError
        at = min(at + size, end)
        yield kind, content, at


def _mp4_is_sound(data: bytes) -> bool:
    parts = _Parts()
    movie = _inside(_boxes(data, parts, 0, len(data)), b"moov")
    kinds = set()
    for kind, start, end in _boxes(data, parts, *movie):
        if kind == b"trak":
            media = _inside(_boxes(data, parts, start, end), b"mdia")
            handler, _ = _inside(_boxes(data, parts, *media), b"hdlr")
            kinds.add(data[handler + 8 : handler + 12])
    return b"soun" in kinds and b"vide" not in kinds


# ---------------- MP3 ----------------

_RATES_1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)  # kbit/s, MPEG 1
_RATES_2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)  # MPEG 2 and 2.5
_SAMPLES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}  # a second, by version
_MP3_SEARCHED = 64 * 1024
"""How far after its tags the sound of an MP3 file is looked for: one cut out of another starts within a frame, and some
programs leave other bytes there."""
_MP3_FRAMES = 3  # so many in a row are no accident


def _frame_size(data: bytes, at: int) -> int | None:
    """The size of the MP3 frame that starts at `at`; None: none does."""
    if len(data) < at + 4 or data[at] != 0xFF or data[at + 1] & 0xE6 != 0xE2:
        return None
    version, rate, sample = data[at + 1] >> 3 & 3, data[at + 2] >> 4, data[at + 2] >> 2 & 3
    bits = (_RATES_1 if version == 3 else _RATES_2)[rate] * 1000
    if version not in _SAMPLES or sample == 3 or not bits:
        return None
    return (144 if version == 3 else 72) * bits // _SAMPLES[version][sample] + (data[at + 2] >> 1 & 1)


def _is_mp3(data: bytes) -> bool:
    """Whether some frames in a row start the file, or come soon after its ID3 tags."""
    first, parts = 0, _Parts()
    while parts.more() and data[first : first + 3] == b"ID3" and len(data) >= first + 10:
        size = 0
        for byte in data[first + 6 : first + 10]:
            size = size << 7 | byte & 0x7F
        first += 10 + size
    start = data.find(b"\xff", first, first + _MP3_SEARCHED)
    while start >= 0:
        at = start
        for _ in range(_MP3_FRAMES):
            size_here = _frame_size(data, at)
            if size_here is None:
                break
            at += size_here
        else:
            return True
        start = data.find(b"\xff", start + 1, first + _MP3_SEARCHED)
    return False
