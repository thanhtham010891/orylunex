"""Moving the tasks that follow a task whose due date moved.
The clock is Thursday 2026-12-10; the org works Monday to Friday here."""

import itertools
import random
from datetime import date, time

import pytest

from orylunex.timeline import shift as shift_module
from orylunex.timeline.shift import FollowersChangedError

MON, TUE, WED, THU, FRI = (date(2026, 12, d) for d in (14, 15, 16, 17, 18))
NEXT_MON = date(2026, 12, 21)


@pytest.fixture
def chain(services):
    """design (Mon to Tue) → build (Wed to Thu) → test (Fri 9:00 to 11:00) → live (a milestone, next Mon); notes, after
    build, has no date."""
    services.settings.update(working_days=[0, 1, 2, 3, 4])
    add = services.tasks.add
    ids = {
        "design": add("Design", start_date=MON, due=TUE).id,
        "build": add("Build", start_date=WED, due=THU).id,
        "test": add("Test", start_date=FRI, start_time=time(9), due=FRI, due_time=time(11)).id,
        "live": add("Live", due=NEXT_MON, type="milestone").id,
        "notes": add("Notes").id,
    }
    for task, blocker in (("build", "design"), ("test", "build"), ("live", "test"), ("notes", "build")):
        services.dependencies.add(ids[task], ids[blocker])
    return ids


def seen(preview):
    """The tasks a preview showed, at the versions it showed: what the page sends back to move them."""
    return {t["id"]: t["version"] for t in preview["tasks"]}


def confirm(services, task_id, old, new):
    """What the page does: a preview, then the move of the tasks it showed."""
    preview = services.shift.preview(task_id, old, new)
    return services.shift.shift(task_id, old, new, seen(preview), preview["plan"])


def dates(services, task_id):
    task = services.task_queries.get(task_id)
    return task.start_date, task.due


def test_the_followers_move_as_many_working_days(services, chain):
    """Design's due date moved from Tuesday to Thursday: 2 working days."""
    answer = confirm(services, chain["design"], TUE, THU)
    assert answer["days"] == 2
    assert [t["title"] for t in answer["tasks"]] == ["Build", "Test", "Live"]  # Notes has no date
    assert dates(services, chain["build"]) == (FRI, NEXT_MON)
    assert dates(services, chain["test"]) == (date(2026, 12, 22), date(2026, 12, 22))
    test = services.task_queries.get(chain["test"])
    assert (test.start_time, test.due_time, test.version) == (time(9), time(11), 2)
    assert dates(services, chain["live"]) == (None, date(2026, 12, 23))
    assert dates(services, chain["design"]) == (MON, TUE)  # the task itself is the user's to change
    assert answer["last_due"] == {"from": "2026-12-21", "to": "2026-12-23"}
    events, _ = services.task_queries.history(chain["build"])
    assert events[0].changes["due"] == {"from": "2026-12-17", "to": "2026-12-21"}


def test_a_preview_saves_nothing_and_says_the_same(services, chain):
    before = [dates(services, i) for i in chain.values()]
    preview = services.shift.preview(chain["design"], TUE, THU)
    assert [dates(services, i) for i in chain.values()] == before
    assert preview["tasks"][0] == {
        "id": chain["build"],
        "title": "Build",
        "project_id": None,
        "start_date": {"from": "2026-12-16", "to": "2026-12-18"},
        "due": {"from": "2026-12-17", "to": "2026-12-21"},
        "version": 1,
    }
    assert preview == services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])


def test_tasks_move_back_too_and_over_holidays(services, chain):
    services.settings.set_holidays([{"date": "2026-12-15", "name": "Day off", "yearly": False}])
    answer = confirm(services, chain["build"], THU, WED)
    assert answer["days"] == -1
    assert dates(services, chain["test"]) == (THU, THU)
    assert dates(services, chain["live"]) == (None, FRI)
    assert services.shift.preview(chain["design"], MON, WED)["days"] == 1  # Tuesday is off


def test_finished_tasks_and_what_follows_them_stay(services, chain):
    services.tasks.complete(chain["design"])
    services.tasks.complete(chain["build"])
    answer = services.shift.preview(chain["design"], TUE, THU)
    assert {k: v for k, v in answer.items() if k != "plan"} == {"days": 2, "tasks": [], "last_due": None}


def test_the_same_date_moves_nothing(services, chain):
    assert confirm(services, chain["design"], TUE, TUE)["tasks"] == []
    assert services.shift.preview(chain["design"], date(2026, 12, 19), date(2026, 12, 20))["days"] == 0  # weekend


def test_one_refused_task_refuses_all(services, chain):
    """Live would move past the last date allowed: nothing moves."""
    services.tasks.update(chain["live"], due=date(2100, 12, 31))
    before = [dates(services, i) for i in chain.values()]
    with pytest.raises(ValueError, match=f"Task {chain['live']} would move outside the years 2000 to 2100"):
        confirm(services, chain["design"], TUE, THU)
    assert [dates(services, i) for i in chain.values()] == before


def test_a_task_refused_by_its_own_rules_is_named(services):
    services.settings.update(working_days=[0, 1, 2, 3, 4])
    first = services.tasks.add("First", due=FRI)
    # Saturday 15:00 to Sunday 10:00: moved by one working day, both land on Monday, and 15:00 is after 10:00.
    odd = services.tasks.add(
        "Odd", start_date=date(2026, 12, 19), start_time=time(15), due=date(2026, 12, 20), due_time=time(10)
    )
    services.dependencies.add(odd.id, first.id)
    with pytest.raises(ValueError, match=f"Task {odd.id}: start_time must be before due_time"):
        confirm(services, first.id, FRI, NEXT_MON)
    assert dates(services, odd.id) == (date(2026, 12, 19), date(2026, 12, 20))


def test_limits(services, chain, monkeypatch):
    with pytest.raises(ValueError, match="at most 260 working days"):
        services.shift.preview(chain["design"], TUE, date(2028, 1, 1))
    monkeypatch.setattr(shift_module, "MAX_FOLLOWERS", 2)
    with pytest.raises(ValueError, match="More than 2 tasks wait"):
        services.shift.preview(chain["design"], TUE, THU)
    with pytest.raises(Exception, match="Task 99 not found"):
        services.shift.preview(99, TUE, THU)


def test_tasks_of_other_projects_move_too(services, chain):
    other = services.projects.add("Other")
    elsewhere = services.tasks.add("Elsewhere", project_id=other.id, due=FRI)
    services.dependencies.add(elsewhere.id, chain["design"])
    moved = {t["title"]: t["project_id"] for t in services.shift.preview(chain["design"], TUE, WED)["tasks"]}
    assert moved == {"Build": None, "Elsewhere": other.id, "Test": None, "Live": None}


def test_a_follower_edited_after_the_preview_moves_none(services, chain):
    """Someone changed a task between the preview and the user's yes: they agreed to another plan."""
    preview = services.shift.preview(chain["design"], TUE, THU)
    services.tasks.update(chain["test"], expected_version=1, due=date(2026, 12, 21))
    before = [dates(services, i) for i in chain.values()]
    with pytest.raises(FollowersChangedError, match=f"Task {chain['test']} changed since the preview"):
        services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    assert [dates(services, i) for i in chain.values()] == before


def test_a_second_yes_moves_nothing_more(services, chain):
    """A double click, or a retry after a lost answer, does not move the tasks twice."""
    preview = services.shift.preview(chain["design"], TUE, THU)
    services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    with pytest.raises(FollowersChangedError):
        services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    assert dates(services, chain["build"]) == (FRI, NEXT_MON)


def test_a_holiday_added_after_the_preview_moves_none(services, chain):
    """The same tasks at the same versions, but a new day off changes where they land: not what the user agreed to."""
    preview = services.shift.preview(chain["design"], TUE, THU)
    services.settings.set_holidays([{"date": "2026-12-21", "name": "Day off", "yearly": False}])
    before = [dates(services, i) for i in chain.values()]
    with pytest.raises(FollowersChangedError, match="differs from the preview"):
        services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    assert [dates(services, i) for i in chain.values()] == before


def test_a_follower_added_or_gone_after_the_preview_moves_none(services, chain):
    preview = services.shift.preview(chain["design"], TUE, THU)
    docs = services.tasks.add("Docs", due=FRI)
    services.dependencies.add(docs.id, chain["design"])
    with pytest.raises(FollowersChangedError, match="tasks that follow changed since the preview"):
        services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    services.dependencies.remove(docs.id, chain["design"])
    services.dependencies.remove(chain["live"], chain["test"])
    with pytest.raises(FollowersChangedError, match="tasks that follow changed since the preview"):
        services.shift.shift(chain["design"], TUE, THU, seen(preview), preview["plan"])
    assert dates(services, chain["build"]) == (WED, THU)


def walked_one_by_one(services, task_id):
    """The tasks that follow, found as they first were: one read of the tasks each task blocks, breadth first."""
    found: dict[int, object] = {}
    todo = [task_id]
    while todo:
        for task in services.dependencies._dependencies.dependents(todo.pop(0)):
            if task.id not in found and task.is_open:
                found[task.id] = task
                todo.append(task.id)
    return [t.id for t in found.values()]


@pytest.mark.parametrize("seed", range(8))
def test_the_followers_are_the_ones_found_task_by_task_in_the_same_order(services, db, seed):
    """On random graphs with finished and trashed tasks, links made in any order: the same tasks, nearest first."""
    rng = random.Random(seed)
    ids = [services.tasks.add(f"T{i}", due=FRI).id for i in range(30)]
    links = [(ids[b], ids[a]) for a in range(30) for b in range(a + 1, 30) if rng.random() < 0.12]
    rng.shuffle(links)
    for task, blocker in links:
        services.dependencies.add(task, blocker)
    # Finished behind the rules' back: whether a blocked task may be Done is not what is tested here.
    for task_id in rng.sample(ids[1:], 4):
        db.query(
            "UPDATE tasks SET status = 'done', completed_at = '2026-12-10T00:00:00+00:00' WHERE id = ?", (task_id,)
        )
    services.tasks.delete(rng.choice(ids[1:]))
    for start in ids[:5]:
        assert [t.id for t in services.shift.followers(start)] == walked_one_by_one(services, start)


def test_the_followers_of_a_long_chain_are_read_in_two_queries(services, db, monkeypatch):
    ids = [services.tasks.add(f"T{i}", due=FRI).id for i in range(60)]
    for blocker, task in itertools.pairwise(ids):
        services.dependencies.add(task, blocker)
    read = []
    query = db.query
    monkeypatch.setattr(db, "query", lambda sql, params=(): read.append(sql) or query(sql, params))
    assert [t.id for t in services.shift.followers(ids[0])] == ids[1:]
    assert len(read) == 2


@pytest.mark.parametrize(("most", "refused"), [(4, False), (3, True)])
def test_as_many_followers_as_the_limit_move_and_one_more_is_refused(services, chain, monkeypatch, most, refused):
    monkeypatch.setattr(shift_module, "MAX_FOLLOWERS", most)
    if refused:
        with pytest.raises(ValueError, match=f"More than {most} tasks wait"):
            services.shift.followers(chain["design"])
    else:
        assert len(services.shift.followers(chain["design"])) == 4
