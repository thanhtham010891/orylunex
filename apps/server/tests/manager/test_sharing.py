"""One account, several projects."""

from orylunex.core.orbit import QuotaLimits
from orylunex.manager.sharing import Sharing

LIMITS, NOW = QuotaLimits(), 1000.0


def fine(five=1, week=1):
    windows = {"five_hour": (five, 9000), "seven_day": (week, 90000)}
    return {"quota": {n: {"used": u, "until": NOW + s, "at": 1} for n, (u, s) in windows.items()}, "away": 0}


def test_while_the_usage_is_not_known_one_project_works():
    sharing = Sharing(clock=lambda: NOW)
    assert sharing.ask(1, "a", LIMITS)[0]
    yes, why = sharing.ask(2, "a", LIMITS)
    assert not yes and "another project works" in why
    assert sharing.ask(3, "b", LIMITS)[0]  # another account
    sharing.note(1, "a", fine())
    assert sharing.ask(2, "a", LIMITS)[0]


def test_all_projects_together_have_a_most_and_a_place_is_given_back():
    sharing = Sharing(2, lambda: NOW)
    sharing.note(1, "a", fine())
    assert [sharing.ask(p, "a", LIMITS)[0] for p in (1, 1, 2)] == [True, True, False]
    sharing.give_back(1)
    assert sharing.ask(2, "a", LIMITS)[0] and not sharing.ask(2, "b", LIMITS)[0]
    sharing.drop(1)
    sharing.give_back(1)  # late: it holds none any more
    assert sharing.ask(3, "b", LIMITS)[0] and not sharing.ask(3, "b", LIMITS)[0]


def test_a_limit_and_an_outage_hold_for_every_project_of_the_account():
    now = [NOW]
    sharing = Sharing(clock=lambda: now[0])
    sharing.note(1, "a", {"quota": {"stopped_until": NOW + 50}, "away": 0})
    assert sharing.ask(2, "a", LIMITS) == (False, "the usage limit was reached")
    now[0] += 60
    sharing.note(1, "a", {"quota": {}, "away": NOW + 100})
    assert sharing.ask(2, "a", LIMITS) == (False, "Claude does not answer")
    sharing.note(2, "a", {"quota": {}, "away": 0})  # it did not ask Claude since
    assert not sharing.ask(2, "a", LIMITS)[0]
    now[0] += 60
    assert sharing.ask(2, "a", LIMITS)[0]


def test_each_project_applies_its_own_limits():
    sharing = Sharing(clock=lambda: NOW)
    sharing.note(1, "a", fine(five=60))
    assert not sharing.ask(1, "a", QuotaLimits(no_new_work_from=10, stop_from=50))[0]
    assert sharing.ask(2, "a", QuotaLimits(no_new_work_from=70, stop_from=90))[0]
