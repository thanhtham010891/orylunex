"""Cleaning of user-entered text."""

import re
import unicodedata
from collections.abc import Callable, Sequence

from orylunex.core.errors import InvalidError

MAX_MENTIONS = 100
"""How many different tasks one text can mention; those after are left as plain text."""

# Code is not read: a fenced block, to a closing fence of the same character at least as long (or the end of an
# unclosed one), and an inline code span, which may go on over single line breaks. The quantifiers are possessive: a
# line of 50,000 backticks took seconds to give up on (ReDoS), and holds the write transaction meanwhile. Not caught,
# as markdown reads them: code indented by four spaces, and fences inside lists or quotes.
_CODE = re.compile(
    r"^ {0,3}(?P<fence>(?P<char>[`~])(?P=char){2,}+)[^\n]*+\n.*?(?:^ {0,3}(?P=fence)(?P=char)*+[ \t]*$|\Z)"
    r"|`(?:[^`\n]|\n(?!\n))*+`",
    re.MULTILINE | re.DOTALL,
)
# `#12` as a word of its own: not `page#12` (a link), `/#12`, `&#12;` (an entity) nor `##12`. At most 15 digits, which
# the web UI reads exactly.
_MENTION = re.compile(r"(?<![\w#/&@])#([1-9][0-9]{0,14})\b")
_ACCENTS = re.compile("[\\u0300-\\u036f]+")


def name_key(value: str) -> str:
    """What two names have in common when they look the same: case ignored, beyond ASCII too, and accents written
    as one character or as a letter followed by its mark (NFC and NFD, as text pasted from some apps)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", value).casefold())


def search_key(value: str) -> str:
    """The form in which search words and tags are compared: lower case, with both ways of writing an accent made one
    (see name_key). A plain letter does not match an accented one."""
    return unicodedata.normalize("NFC", value.lower())


def without_accents(folded: str) -> str:
    """A folded text with plain letters only: what is typed on a keyboard without accents."""
    if folded.isascii():
        return folded
    return _ACCENTS.sub("", unicodedata.normalize("NFD", folded)).replace("đ", "d")


def fold_to_find(key: str) -> Callable[[str], str]:
    """How to fold a text in which the words `key` (folded) are looked for: words typed without accents are found with
    any, those with accents only as they are written."""
    return search_key if without_accents(key) != key else lambda value: without_accents(search_key(value))


def clean_required(value: str, label: str, max_length: int) -> str:
    value = value.strip()
    if not value:
        raise InvalidError(f"{label} must not be empty")
    if len(value) > max_length:
        raise InvalidError(f"{label} must be at most {max_length} characters")
    return value


def clean_optional(value: str | None, label: str, max_length: int) -> str:
    value = (value or "").strip()
    if len(value) > max_length:
        raise InvalidError(f"{label} must be at most {max_length} characters")
    return value


_JOINERS = "\u200c\u200d"


def printable(text: str) -> str:
    """Without what a terminal obeys, or a line of its own in a log: for names somebody else may have chosen. Every
    space stays, and what joins letters or emoji, so that the path of a file can be copied."""
    return "".join(c if c.isprintable() or c in _JOINERS or unicodedata.category(c) == "Zs" else "?" for c in text)


def in_columns(rows: Sequence[Sequence[str]]) -> str:
    """Rows of equal length, one a line, each column as wide as its longest cell: how every command shows a table."""
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return "\n".join("  ".join(f"{c:{w}}" for c, w in zip(row, widths, strict=True)).rstrip() for row in rows)


def outside_code(text: str) -> str:
    """The text with its code blanked, as markdown shows it: what a mention may be read in."""
    return _CODE.sub(" ", text)


_BOX = re.compile(r"^([ \t>]*(?:[-*+]|\d{1,9}[.)])[ \t]+)\[[ xX]\]", re.MULTILINE)


def unticked(text: str) -> str:
    """The text with every box of its task lists unticked."""
    return _BOX.sub(r"\1[ ]", text)


def only_ticks(before: str, after: str) -> bool:
    """Whether two texts differ in the ticks of their task lists only: ticking a box is not writing the text."""
    return unticked(before) == unticked(after)


def mentioned_ids(text: str) -> list[int]:
    """The task numbers a text mentions as `#12`, outside code: the first MAX_MENTIONS different ones, sorted."""
    found: dict[int, None] = {}
    for match in _MENTION.finditer(outside_code(text)):
        found[int(match.group(1))] = None
        if len(found) == MAX_MENTIONS:
            break
    return sorted(found)
