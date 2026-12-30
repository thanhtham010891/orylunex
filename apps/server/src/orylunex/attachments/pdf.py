"""The text of a PDF file, page by page. A damaged file, or one made for it, can keep a library busy for ever or fill
the memory, so each is read in a process of its own that ends at its limits (attachments/pdf_child.py)."""

import json
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

from orylunex.attachments.pdf_child import ENDED, LOCKED, MAX_SECONDS
from orylunex.core.errors import InvalidError


@dataclass(frozen=True)
class PdfPage:
    number: int
    text: str | None  # None: it could not be read


@dataclass(frozen=True)
class PdfText:
    count: int
    pages: list[PdfPage]


def _lines(content: bytes, first: int, enough: int) -> list[dict[str, Any]]:
    command = [sys.executable, "-I", "-m", "orylunex.attachments.pdf_child", str(first), str(enough)]
    try:
        done = subprocess.run(
            command,
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
            timeout=MAX_SECONDS + 5,  # it ends itself before
            check=False,
        )
        printed = done.stdout
        if not printed and done.returncode > 0 and done.returncode != ENDED:
            raise RuntimeError(f"The process that reads PDF files does not work: it ended with {done.returncode}")
    except subprocess.TimeoutExpired as late:
        printed = late.stdout or b""
    # What follows the last end of a line was cut off.
    return [json.loads(line) for line in printed.split(b"\n")[:-1]]


def pdf_text(content: bytes, first: int, enough: int) -> PdfText:
    """The pages from `first` on, until they have `enough` characters together; at least one, unless `first` is after
    the last. InvalidError when nothing of the file can be read."""
    lines = _lines(content, first, enough)
    if not lines:
        raise InvalidError("It takes too long, or too much memory")
    refused = lines[0].get("refused")
    if refused is not None:
        raise InvalidError("It opens only with a password" if refused == LOCKED else "It is damaged")
    count: int = lines[0]["count"]
    pages = [PdfPage(line["page"], line["text"]) for line in lines[1:]]
    if not pages and first <= count:  # the process ended at this page
        pages = [PdfPage(first, None)]
    return PdfText(count, pages)
