"""Limits and content checks of uploaded files.

The content type is detected from the bytes, never taken from the client, and must match the
file extension.
"""

import json
import re
import unicodedata

from orylunex.attachments.audio import AUDIO_EXTENSIONS, audio_type
from orylunex.core.errors import InvalidError, TooLargeError, UnsupportedTypeError

MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024  # bytes
MAX_AUDIO_SIZE = 50 * 1024 * 1024  # nearly an hour at 128 kbit/s
MAX_ATTACHMENTS_PER_TASK = 20
MAX_FILENAME_LENGTH = 255

PDF_TYPE = "application/pdf"
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_TYPES = {"text/plain", "text/markdown", "text/csv", "application/json"}
AUDIO_TYPES = set(AUDIO_EXTENSIONS.values())

# extension -> content type
EXTENSIONS = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "pdf": PDF_TYPE,
    "txt": "text/plain",
    "md": "text/markdown",
    "csv": "text/csv",
    "json": "application/json",
    **AUDIO_EXTENSIONS,
}

# Control characters allowed in text files: tab, line feed, form feed, carriage return.
_TEXT_CONTROL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")


class FileTooLargeError(TooLargeError):
    pass


class UnsupportedFileError(UnsupportedTypeError):
    pass


def clean_filename(name: str) -> str:
    """Keep only the last path component, normalize Unicode and drop control characters."""
    name = unicodedata.normalize("NFC", name)
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip().strip(".").strip()
    if not name:
        raise InvalidError("File name is empty")
    if len(name) > MAX_FILENAME_LENGTH:
        raise InvalidError(f"File name must be at most {MAX_FILENAME_LENGTH} characters")
    return name


def _extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def size_limit(filename: str) -> int:
    """The most bytes a file of this name may have."""
    return MAX_AUDIO_SIZE if _extension(filename) in AUDIO_EXTENSIONS else MAX_ATTACHMENT_SIZE


def _sniff_binary(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return PDF_TYPE
    return None


def detect_content_type(filename: str, data: bytes) -> str:
    """The content type of `data`, which must agree with the extension of `filename`."""
    extension = _extension(filename)
    expected = EXTENSIONS.get(extension)
    if expected is None:
        allowed = ", ".join(sorted(EXTENSIONS))
        raise UnsupportedFileError(f"File type not allowed. Allowed extensions: {allowed}")

    sniffed = audio_type(data) if expected in AUDIO_TYPES else _sniff_binary(data)
    if expected in TEXT_TYPES:
        if sniffed is not None:
            raise UnsupportedFileError(f"File content does not match the .{extension} extension")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise UnsupportedFileError("Text files must be UTF-8 encoded") from None
        if _TEXT_CONTROL.search(text):
            raise UnsupportedFileError("Text files must not contain binary data")
        if expected == "application/json":
            try:
                json.loads(text)
            except ValueError:
                raise UnsupportedFileError("File is not valid JSON") from None
            except RecursionError:
                raise UnsupportedFileError("File is JSON nested too deeply") from None
        return expected
    if sniffed != expected:
        raise UnsupportedFileError(f"File content does not match the .{extension} extension")
    return expected
