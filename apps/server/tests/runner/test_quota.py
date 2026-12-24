import pytest

from orylunex.runner.orbitfile import QuotaLimits
from orylunex.runner.quota import WEEK, allowance, limited, note, read_event

NOW = 1_800_000_000


def figures(five, week, gone=50):
    """`gone`: percent of the week gone by."""
    return {
        "five_hour": {"used": five, "until": NOW + 600},
        "seven_day": {"used": week, "until": NOW + WEEK * (100 - gone) / 100},
    }


@pytest.mark.parametrize(
    ("quota", "start", "new_work", "single"),
    [
        (figures(10, 10), True, True, False),
        (figures(60, 10), True, False, False),
        (figures(80, 10), False, False, True),
        (figures(10, 59), True, True, False),
        (figures(10, 61), True, True, True),
        (figures(10, 85, gone=99), False, False, True),
        ({}, True, True, True),
        ({"five_hour": {"used": 99, "until": NOW - 1}}, True, True, True),  # started again since
    ],
)
def test_what_may_start(quota, start, new_work, single):
    may = allowance(quota, QuotaLimits(), NOW)
    assert (may.start, may.new_work, may.single) == (start, new_work, single)


def test_the_limit_holds_until_the_window_starts_again():
    quota = figures(10, 10)
    limited(quota, {"resetsAt": NOW + 100}, NOW)
    assert not allowance(quota, QuotaLimits(), NOW + 99).start
    assert allowance(quota, QuotaLimits(), NOW + 101).start
    limited(quota, {"resetsAt": NOW + 9000}, NOW)
    limited(quota, None, NOW)  # another session, that was told no time
    assert quota["stopped_until"] == NOW + 9000
    limited(quota, None, NOW + 9000)
    assert quota["stopped_until"] == NOW + 9000 + 1800


def test_the_newest_figures_are_kept_whichever_session_ends_last():
    quota = figures(10, 10)  # of a state from before the figures had a time
    note(quota, {"five_hour": {"used": 81, "until": NOW + 600, "at": NOW}})
    note(quota, {"five_hour": {"used": 40, "until": NOW + 600, "at": NOW - 60}})
    assert not allowance(quota, QuotaLimits(), NOW).start
    note(quota, {"five_hour": {"used": 1, "until": NOW + 9000, "at": NOW + 1}})
    assert allowance(quota, QuotaLimits(), NOW + 1).new_work


def test_an_event_of_claude_code():
    info = {
        "status": "allowed",
        "unifiedWindows": {
            "five_hour": {"utilization": 0.02, "resetsAt": NOW},
            "seven_day": {"utilization": 0.23, "resetsAt": NOW},
        },
    }
    assert read_event(info, 7) == {
        "five_hour": {"used": 2, "until": NOW, "at": 7},
        "seven_day": {"used": 23, "until": NOW, "at": 7},
    }
    assert read_event({"unifiedWindows": None}, 7) == {}
