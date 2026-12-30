"""Limits and content checks of uploaded files.

The content type is detected from the bytes, never taken from the client, and must match the
file extension.
"""

import json
import re
import unicodedata

from orylunex.core.errors import InvalidError, TooLargeError, UnsupportedTypeError

MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024  # bytes
MAX_ATTACHMENTS_PER_TASK = 20
MAX_FILENAME_LENGTH = 255

PDF_TYPE = "application/pdf"
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_TYPES = {"text/plain", "text/markdown", "text/csv", "application/json"}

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
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    expected = EXTENSIONS.get(extension)
    if expected is None:
        allowed = ", ".join(sorted(EXTENSIONS))
        raise UnsupportedFileError(f"File type not allowed. Allowed extensions: {allowed}")

    sniffed = _sniff_binary(data)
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
