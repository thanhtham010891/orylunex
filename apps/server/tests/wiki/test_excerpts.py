import unicodedata

import pytest

from orylunex.core.text import fold_to_find
from orylunex.wiki.excerpts import around, first_line
from orylunex.wiki.models import EXCERPT


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("", ""),
        ("\n\n## Backups\nEach night", "Backups"),
        ("> - [x] done\n", "done"),
        ("1. First", "First"),
        ("-5 degrees", "-5 degrees"),
        ("#12 is done", "#12 is done"),
        ("x" * 200, "x" * EXCERPT + "…"),
    ],
)
def test_the_first_line_is_without_its_marks(text, line):
    assert first_line(text) == line


@pytest.mark.parametrize(
    ("text", "key", "line"),
    [
        ("One\n- Two lamps\nThree", "lamps", "Two lamps"),
        ("One\nTwo", "zebra", "One"),
        ("One\n# Heading", "# heading", "Heading"),
        ("a " * 100 + "Needle" + " b" * 100, "needle", None),
        ("Đèn " * 80 + "Sân khấu", "sân khấu", None),
        ("İ" * 400 + "needle", "needle", None),
        ("Đèn " * 80 + "Sân khấu", "san khau", None),
        (unicodedata.normalize("NFD", "Đèn sân khấu để ở đây. " * 20) + "needle", "needle", None),
    ],
)
def test_the_line_of_a_search_shows_the_words(text, key, line):
    found = around(text, key)
    assert len(found) <= EXCERPT + 2
    if line is not None:
        assert found == line
    else:
        assert key in fold_to_find(key)(found)
