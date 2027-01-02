"""A line of a page's text, for a list."""

import re
import unicodedata

from orylunex.core.text import fold_to_find
from orylunex.wiki.models import EXCERPT

# What markdown starts a line with: a heading, a quote, an item of a list with its box.
_MARKS = re.compile(r"^(?:[ \t>]|#{1,6}[ \t]|[-*+][ \t]|\d{1,9}[.)][ \t]|\[[ xX]\][ \t])+")
BEFORE = 60
"""How much of a long line stands before the words that were looked for."""


def _plain(line: str) -> str:
    return _MARKS.sub("", line).strip()


def first_line(text: str) -> str:
    line = next((plain for line in text.splitlines() if (plain := _plain(line))), "")
    return line if len(line) <= EXCERPT else line[:EXCERPT].rstrip() + "…"


def around(text: str, key: str) -> str:
    """The line with the words `key` (folded: core/text.py) in it, cut around them; the first line when none has."""
    fold = fold_to_find(key)
    for line in text.splitlines():
        if key not in fold(line):
            continue
        plain = unicodedata.normalize("NFC", _plain(line))  # as the words are folded
        if len(plain) <= EXCERPT or key not in fold(plain):
            return first_line(plain)
        folded, at = fold(plain).index(key), 0
        while folded > 0:  # folding makes a few letters longer
            folded -= len(fold(plain[at]))
            at += 1
        start = max(0, min(at - BEFORE, len(plain) - EXCERPT))
        end = start + EXCERPT
        return ("…" if start else "") + plain[start:end].strip() + ("…" if end < len(plain) else "")
    return first_line(text)
