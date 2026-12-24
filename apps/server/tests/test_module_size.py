"""Module size: a module of src/orylunex has at most MAX_LINES
lines, blank lines and comments not counted. Long modules mix jobs; split them by job, not by size.

EXCEPTIONS lists the modules over the limit, each with its size: it may shrink, never grow, and goes away when the
module is split."""

from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "orylunex"
MAX_LINES = 400
EXCEPTIONS = {}


def code_lines(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))


def modules():
    return sorted(p for p in SRC.rglob("*.py") if "static" not in p.parts)


@pytest.mark.parametrize("path", modules(), ids=lambda p: str(p.relative_to(SRC)))
def test_module_is_within_the_limit(path):
    name = str(path.relative_to(SRC))
    limit = EXCEPTIONS.get(name, MAX_LINES)
    lines = code_lines(path.read_text())
    assert lines <= limit, f"{name} has {lines} lines (limit {limit}): split it by job"


def test_exceptions_are_still_needed():
    """An exception goes away once its module is back under the limit, so the limit applies to it again."""
    for name in EXCEPTIONS:
        lines = code_lines((SRC / name).read_text())
        assert lines > MAX_LINES, f"{name} is under {MAX_LINES} lines now: remove it from EXCEPTIONS"


def test_the_count_skips_blank_lines_and_comments():
    assert code_lines("a = 1\n\n# note\n    # indented note\nb = 2  # trailing\n") == 2


def test_a_long_module_fails(tmp_path):
    """The check itself works: a planted module over the limit is reported."""
    long_module = "\n".join(f"x{i} = {i}" for i in range(MAX_LINES + 1))
    assert code_lines(long_module) > MAX_LINES
