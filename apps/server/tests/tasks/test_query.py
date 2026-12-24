from datetime import date, timedelta

import pytest

from orylunex.tasks.models import Page, Priority, TaskSearch


@pytest.fixture
def seeded(service, clock, queries):
    """Four tasks; returns the read-only views over them."""
    service.add("Bravo", Priority.LOW, due=date(2026, 12, 20), tags=["home"])
    clock.now += timedelta(minutes=1)
    service.add("alpha", Priority.HIGH, due=date(2026, 12, 5), tags=["work"])
    clock.now += timedelta(minutes=1)
    service.add("Charlie", Priority.MEDIUM, tags=["work", "urgent"])
    clock.now += timedelta(minutes=1)
    done = service.add("Delta", Priority.HIGH, due=date(2026, 12, 1))
    service.complete(done.id)
    return queries


def titles(tasks):
    return [t.title for t in tasks]


def test_default_order(seeded):
    assert titles(seeded.query()) == ["alpha", "Charlie", "Bravo", "Delta"]
    assert titles(seeded.query(page=Page(order="desc"))) == ["Delta", "Bravo", "Charlie", "alpha"]


def test_filter_by_priority_and_tag(seeded):
    assert titles(seeded.query(TaskSearch(priority=Priority.HIGH))) == ["alpha", "Delta"]
    assert titles(seeded.query(TaskSearch(tags=["WORK"]))) == ["alpha", "Charlie"]


def test_filter_by_due_range_excludes_tasks_without_due(seeded):
    assert titles(
        seeded.query(TaskSearch(due_from=date(2026, 12, 5), due_to=date(2026, 12, 20)), Page(sort="due"))
    ) == [
        "alpha",
        "Bravo",
    ]
    assert titles(seeded.query(TaskSearch(due_to=date(2026, 12, 4)))) == ["Delta"]


def test_due_range_must_be_ordered(seeded):
    with pytest.raises(ValueError, match="due_from"):
        seeded.query(TaskSearch(due_from=date(2026, 12, 2), due_to=date(2026, 12, 1)))


def test_sort_by_due_puts_undated_last_in_both_orders(seeded):
    assert titles(seeded.query(page=Page(sort="due"))) == ["Delta", "alpha", "Bravo", "Charlie"]
    assert titles(seeded.query(page=Page(sort="due", order="desc"))) == ["Bravo", "alpha", "Delta", "Charlie"]


def test_sort_by_title_is_case_insensitive(seeded):
    assert titles(seeded.query(page=Page(sort="title"))) == ["alpha", "Bravo", "Charlie", "Delta"]


def test_sort_by_title_and_the_tag_filter_follow_an_edit(service, seeded):
    """Both read keys stored with the text: a renamed title sorts by its new name; a tag taken off no longer matches,
    and one added, written with an accent of two code points, matches as the filter folds it."""
    (bravo,) = seeded.query(TaskSearch(q="bravo"))
    service.update(bravo.id, title="echo", tags=["Cafe\u0301"])
    assert titles(seeded.query(page=Page(sort="title"))) == ["alpha", "Charlie", "Delta", "echo"]
    assert titles(seeded.query(TaskSearch(tags=["home"]))) == []
    assert titles(seeded.query(TaskSearch(tags=["café"]))) == ["echo"]


def test_sort_by_priority(seeded):
    assert titles(seeded.query(page=Page(sort="priority", order="desc"))) == ["Delta", "alpha", "Charlie", "Bravo"]


def test_sort_by_created_at(seeded):
    assert titles(seeded.query(page=Page(sort="created_at", order="desc"))) == ["Delta", "Charlie", "alpha", "Bravo"]


def test_sort_by_completed_at_ignores_later_edits(service, clock, queries):
    """The Done column shows the most recently finished first: editing a done task does not move it up."""
    first = service.add("First done")
    second = service.add("Second done")
    service.complete(first.id)
    clock.now += timedelta(minutes=1)
    service.complete(second.id)
    clock.now += timedelta(minutes=1)
    service.update(first.id, title="First done, renamed")
    assert titles(queries.query(TaskSearch(status="done"), Page(sort="completed_at", order="desc"))) == [
        "Second done",
        "First done, renamed",
    ]


def test_filters_combine(seeded):
    assert titles(seeded.query(TaskSearch(status="open", tags=["work"], q="char"))) == ["Charlie"]
