import pytest

from orylunex.core.text import MAX_MENTIONS, mentioned_ids


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("See #12 and #3, then #12 again", [3, 12]),
        ("#7 starts the line", [7]),
        ("(#4), #5. #6!", [4, 5, 6]),
        ("page#12 /#13 &#14; ##15 @#16 #0 #017 #12abc", []),
        ("# Heading\n#8", [8]),
        ("`#1` in code, #2 outside", [2]),
        ("```\n#1 in a block\n```\n#2 after it", [2]),
        ("~~~ js\n#1\n~~~\n#2", [2]),
        ("```\n#1 never closed\n#2", []),
        ("````\n#1\n`````\n#2", [2]),  # a longer closing fence closes it
        ("```\n#1\n~~~\n#2", []),  # a fence of the other character does not
        ("`foo\n#1 bar` #2", [2]),  # inline code over a line break
        ("`foo\n\n#1 bar` #2", [1, 2]),  # a blank line ends the paragraph, and the span with it
        ("#999999999999999 #1000000000000000", [999999999999999]),  # 15 digits at most
    ],
)
def test_finds_the_tasks_a_text_mentions(text, ids):
    assert mentioned_ids(text) == ids


def test_keeps_the_first_mentions_only():
    text = " ".join(f"#{n}" for n in range(MAX_MENTIONS + 50, 0, -1))
    ids = mentioned_ids(text)
    assert len(ids) == MAX_MENTIONS
    assert ids[0] == 51


@pytest.mark.parametrize(
    "text",
    [
        "```" + "`#1 " * 12_000 + "#" * 2_000,
        "`" * 50_000,  # an opening fence that never ends its line took seconds (ReDoS)
        "~" * 50_000,
        " " + "`" * 49_999,
        "```\n" * 12_500,
        "`a\n" * 12_500,
    ],
)
def test_reads_a_long_text_quickly(text):
    import time

    started = time.perf_counter()
    mentioned_ids(text)
    assert time.perf_counter() - started < 0.2
