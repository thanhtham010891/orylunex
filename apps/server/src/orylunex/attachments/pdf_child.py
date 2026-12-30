"""The process that reads one PDF file: `python -m orylunex.attachments.pdf_child FIRST ENOUGH`, the file on its
standard input. Each line it prints is JSON: how many pages there are, then each page as soon as it is read, so that
what was read before it ended is not lost. attachments/pdf.py starts it and knows what its end means."""

import json
import logging
import os
import resource
import sys
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from io import BytesIO
from pathlib import Path
from typing import Any

MAX_SECONDS = 10.0
"""How long it may live: the calls of all agents wait for it."""
GOOD_SECONDS = 4.0
"""After this it begins no further page."""
ENDED = 3
"""What it exits with at a limit. An error of Python is 1."""
MAX_MEMORY = 1024 * 1024 * 1024
MAX_PAGES = 50  # in one answer
MAX_PAGE = 1_000_000
"""The most characters of a page: more is no page anybody wrote."""

LOCKED, DAMAGED = "locked", "damaged"

Say = Callable[[dict[str, Any]], None]


def clean(text: str) -> str:
    """Without control characters and halves of characters, which a file can hold and no answer may."""
    whole = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8", "ignore").decode()
    return "".join(c for c in whole if c in "\n\t" or not (c < " " or "\x7f" <= c <= "\x9f")).strip()


def read(content: bytes, first: int, enough: int, say: Say) -> None:
    """Says the pages from `first` on, until they have `enough` characters together."""
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError, WrongPasswordError

    begun = time.monotonic()
    try:
        reader = PdfReader(BytesIO(content))
        count = len(reader.pages)
    except (FileNotDecryptedError, WrongPasswordError):
        return say({"refused": LOCKED})
    except Exception:
        return say({"refused": DAMAGED})
    say({"count": count})
    found = 0
    for number in range(first, min(count, first + MAX_PAGES - 1) + 1):
        try:
            text = clean(reader.pages[number - 1].extract_text())
        except Exception:  # one page may be damaged, and the others whole
            text = None
        if text is not None and len(text) > MAX_PAGE:
            text = None
        say({"page": number, "text": text})
        found += len(text or "")
        if found >= enough or time.monotonic() - begun > GOOD_SECONDS:
            return None
    return None


def memory() -> int:
    """The bytes this process has in memory; on macOS, the most it had."""
    now = Path("/proc/self/statm")  # Linux: its "most" may be that of the process that started this one
    if now.exists():
        return int(now.read_text().split()[1]) * resource.getpagesize()
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def watch() -> None:
    """Ends the process at its limits, also when who started it is gone."""
    end = time.monotonic() + MAX_SECONDS
    while time.monotonic() < end and memory() < MAX_MEMORY:
        time.sleep(0.05)
    os._exit(ENDED)


def main() -> None:
    logging.disable()  # what the library says of the file goes nowhere
    # The system ends it when one long step keeps the thread below from its turn.
    seconds = int(MAX_SECONDS) + 1
    with suppress(ValueError, OSError):  # a lower limit is there already
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds + 1))
    threading.Thread(target=watch, daemon=True).start()
    out = sys.stdout.buffer

    def say(line: dict[str, Any]) -> None:
        out.write(json.dumps(line).encode() + b"\n")
        out.flush()

    read(sys.stdin.buffer.read(), int(sys.argv[1]), int(sys.argv[2]), say)


if __name__ == "__main__":
    main()
