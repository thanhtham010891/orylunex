import unicodedata
from dataclasses import replace
from datetime import date, time, timedelta

import pytest

from orylunex.tasks.fields import MAX_DESCRIPTION_LENGTH, MAX_TITLE_LENGTH
from orylunex.tasks.lookup import TaskNotFoundError
from orylunex.tasks.models import TaskSearch, TaskStatus, TaskType

# ---------- add ----------


def test_add_assigns_incrementing_ids(service):
    first = service.add("A")
    second = service.add("B")
    assert (first.id, second.id) == (1, 2)


def test_add_strips_title(service):
    task = service.add("  Buy milk  ")
    assert task.title == "Buy milk"


@pytest.mark.parametrize("bad_title", ["", "   ", "x" * (MAX_TITLE_LENGTH + 1)])
def test_add_rejects_invalid_title(service, bad_title):
    with pytest.raises(ValueError):
        service.add(bad_title)


def test_add_accepts_title_at_max_length(service):
    task = service.add("x" * MAX_TITLE_LENGTH)
    assert len(task.title) == MAX_TITLE_LENGTH


def test_add_normalizes_tags(service):
    task = service.add("T", tags=["Work", " work ", "", "Home"])
    assert task.tags == ["home", "work"]


# ---------- complete / delete ----------


def test_complete_marks_task_done(filled_service):
    task = filled_service.complete(2)
    assert task.done is True
    assert filled_service.get(2).done is True


def test_complete_unknown_id_raises(service):
    with pytest.raises(TaskNotFoundError, match="Task 99 not found"):
        service.complete(99)


def test_delete_removes_task(filled_service, queries):
    filled_service.delete(1)
    assert [t.id for t in queries.tasks] == [2, 3]


# ---------- open tasks ----------


def test_unfinished_tasks_sorted_by_priority_and_exclude_done(filled_service, queries):
    filled_service.complete(3)
    titles = [t.title for t in queries.query(TaskSearch(status="unfinished"))]
    assert titles == ["Fix prod bug", "Write report"]


# ---------- description & timestamps ----------


def test_add_sets_description_and_timestamps(service, clock):
    task = service.add("T", description="  some details  ")
    assert task.description == "some details"
    assert task.created_at == task.updated_at == clock.now


def test_add_accepts_a_description_of_50000_characters(service):
    """Long enough for a spec of some twenty pages written in markdown."""
    assert MAX_DESCRIPTION_LENGTH == 50000
    assert len(service.add("T", description="x" * 50000).description) == 50000


def test_add_rejects_too_long_description(service):
    with pytest.raises(ValueError, match="Description"):
        service.add("T", description="x" * (MAX_DESCRIPTION_LENGTH + 1))


# ---------- update ----------


def test_update_changes_only_given_fields(filled_service, clock):
    original = filled_service.get(3)
    clock.now = clock.now + timedelta(hours=1)

    updated = filled_service.update(3, title="Review PR #42", description="Check tests")

    assert updated.title == "Review PR #42"
    assert updated.description == "Check tests"
    assert updated.priority == original.priority
    assert updated.tags == original.tags
    assert updated.created_at == original.created_at
    assert updated.updated_at == clock.now
    assert filled_service.get(3) == updated


def test_update_can_clear_due_date(filled_service):
    assert filled_service.update(2, due=None).due is None


def test_update_normalizes_tags(filled_service):
    assert filled_service.update(1, tags=["B", "a", "b"]).tags == ["a", "b"]


def test_update_invalid_field_leaves_task_unchanged(filled_service):
    before = filled_service.get(1)
    with pytest.raises(ValueError):
        filled_service.update(1, description="new", title="   ")
    assert filled_service.get(1) == before


def test_update_rejects_unknown_field(filled_service):
    with pytest.raises(ValueError, match="Unknown field"):
        filled_service.update(1, id=99)


def test_update_unknown_task_raises(service):
    with pytest.raises(TaskNotFoundError):
        service.update(1, title="x")


def test_reopen(filled_service):
    filled_service.complete(1)
    assert filled_service.reopen(1).done is False


def test_delete_unknown_task_raises(service):
    with pytest.raises(TaskNotFoundError):
        service.delete(1)


# ---------- search / stats ----------


def test_search_matches_title_and_description_case_insensitive(service, queries):
    service.add("Buy milk")
    service.add("Call mom", description="Ask about MILK recipe")
    service.add("Gym")
    assert [t.title for t in queries.query(TaskSearch(q="milk"))] == ["Buy milk", "Call mom"]


def test_search_and_tags_treat_both_ways_of_writing_an_accent_alike(service, queries, repo):
    """Text pasted from some apps writes an accent as a letter and its mark (NFD); keyboards write one character."""
    nfc, nfd = (lambda text: unicodedata.normalize("NFC", text)), (lambda text: unicodedata.normalize("NFD", text))
    pasted = service.add(nfd("Kế hoạch quý"), description=nfd("Gửi báo cáo"), tags=[nfd("Việc")])
    typed = service.add("Typed", tags=[nfc("việc")])
    assert pasted.tags == typed.tags == [nfc("việc")]
    for words in (nfc("kế hoạch"), nfd("KẾ HOẠCH"), nfc("báo cáo")):
        assert [t.title for t in queries.query(TaskSearch(q=words))] == [pasted.title], words
    assert queries.query(TaskSearch(q="ke hoach")) == []  # accents still count
    for tag in (nfc("việc"), nfd("VIỆC")):
        assert {t.title for t in queries.query(TaskSearch(tags=[tag]))} == {pasted.title, "Typed"}, tag
    old = repo.add(replace(typed, id=None, title="Old", tags=[nfd("việc")]))  # saved before tags were made NFC
    assert old.id in {t.id for t in queries.query(TaskSearch(tags=[nfc("việc")]))}


def test_stats_with_overdue(filled_service, queries):
    filled_service.complete(1)
    assert queries.stats(today=date(2026, 12, 10)) == {
        "total": 3,
        "open": 2,
        "in_progress": 0,
        "pending": 0,
        "done": 1,
        "missed": 0,
        "skipped": 0,
        "percent_done": 33,
        "overdue": 1,
    }


def test_stats_empty(service, queries):
    assert queries.stats() == {
        "total": 0,
        "open": 0,
        "in_progress": 0,
        "pending": 0,
        "done": 0,
        "missed": 0,
        "skipped": 0,
        "percent_done": 0,
    }


# ---------- types and statuses ----------


def test_new_tasks_are_normal_and_open(service):
    task = service.add("A")
    assert (task.type, task.status, task.completed_at) == (TaskType.NORMAL, TaskStatus.OPEN, None)


@pytest.mark.parametrize("task_type", [TaskType.SCHEDULE, "unknown"])
def test_other_types_cannot_be_created(service, task_type):
    with pytest.raises(ValueError):
        service.add("A", type=task_type)


def test_completion_time_is_set_and_cleared(service, clock):
    task = service.add("A")
    done = service.complete(task.id)
    assert done.completed_at == clock()
    assert service.get(task.id).completed_at == clock()
    assert service.reopen(task.id).completed_at is None


@pytest.mark.parametrize("status", ["skipped", "missed"])
def test_normal_task_cannot_be_skipped_or_missed(service, status):
    task = service.add("A")
    with pytest.raises(ValueError, match="cannot be set"):
        service.update(task.id, status=status)
    assert service.get(task.id).status == TaskStatus.OPEN


def test_query_by_type(service, queries):
    service.add("A")
    assert [t.title for t in queries.query(TaskSearch(types=[TaskType.NORMAL]))] == ["A"]
    assert queries.query(TaskSearch(types=[TaskType.SCHEDULE])) == []


# ---------- in progress ----------


def test_in_progress_is_unfinished_work(service):
    task = service.add("T", due=date(2026, 1, 1))
    started = service.update(task.id, status=TaskStatus.IN_PROGRESS)
    assert started.status == TaskStatus.IN_PROGRESS
    assert started.is_open and started.completed_at is None
    assert started.is_overdue(date(2026, 1, 2))
    done = service.update(task.id, status=TaskStatus.DONE)
    assert done.completed_at is not None
    assert service.update(task.id, status=TaskStatus.IN_PROGRESS).completed_at is None


def test_status_change_to_in_progress_is_in_the_history(service, queries):
    task = service.add("T")
    service.update(task.id, status=TaskStatus.IN_PROGRESS)
    events, _ = queries.history(task.id)
    assert events[0].changes == {"status": {"from": "open", "to": "in_progress"}}


def test_milestone_is_never_in_progress(service):
    milestone = service.add("Launch", type=TaskType.MILESTONE, due=date(2026, 12, 20))
    with pytest.raises(ValueError):
        service.update(milestone.id, status=TaskStatus.IN_PROGRESS)


def test_stats_count_in_progress_apart(service, queries):
    service.update(service.add("A").id, status=TaskStatus.IN_PROGRESS)
    service.add("B")
    stats = queries.stats()
    assert (stats["open"], stats["in_progress"], stats["done"]) == (1, 1, 0)
    assert [t.title for t in queries.query(TaskSearch(status="unfinished"))] == ["A", "B"]


# ---------- times of day ----------


def test_add_with_times(service):
    task = service.add(
        "Call", start_date=date(2026, 12, 15), start_time=time(9, 0), due=date(2026, 12, 15), due_time=time(10, 30)
    )
    stored = service.get(task.id)
    assert (stored.start_time, stored.due_time) == (time(9, 0), time(10, 30))
    assert stored.to_dict()["start_time"] == "09:00" and stored.to_dict()["due_time"] == "10:30"


@pytest.mark.parametrize(
    "fields",
    [
        {"start_time": time(9, 0)},  # no start date
        {"due_time": time(9, 0)},  # no due date
        {
            "start_date": date(2026, 12, 15),
            "start_time": time(11, 0),
            "due": date(2026, 12, 15),
            "due_time": time(10, 0),
        },  # ends before it starts
        {
            "start_date": date(2026, 12, 15),
            "start_time": time(10, 0),
            "due": date(2026, 12, 15),
            "due_time": time(10, 0),
        },  # ends when it starts
    ],
)
def test_add_rejects_bad_times(service, fields):
    with pytest.raises(ValueError):
        service.add("T", **fields)


def test_times_on_different_days_need_no_order(service):
    task = service.add(
        "T", start_date=date(2026, 12, 14), start_time=time(17, 0), due=date(2026, 12, 15), due_time=time(9, 0)
    )
    assert task.due_time == time(9, 0)


def test_clearing_a_date_clears_its_time(service):
    task = service.add("T", due=date(2026, 12, 15), due_time=time(17, 0))
    cleared = service.update(task.id, due=None)
    assert (cleared.due, cleared.due_time) == (None, None)
    with pytest.raises(ValueError):
        service.update(task.id, due=None, due_time=time(8, 0))


def test_time_changes_are_in_the_history(service, queries):
    task = service.add("T", due=date(2026, 12, 15))
    service.update(task.id, due_time=time(17, 0))
    events, _ = queries.history(task.id)
    assert events[0].changes == {"due_time": {"from": None, "to": "17:00"}}


@pytest.mark.parametrize(
    "tags, message",
    [([f"t{i}" for i in range(11)], "at most 10 tags"), (["x" * 31], "at most 30 characters")],
)
def test_add_refuses_too_many_or_too_long_tags(service, tags, message):
    """The service checks the tags itself: callers other than the API (the assistant, the sample) reach it too."""
    with pytest.raises(ValueError, match=message):
        service.add("T", tags=tags)


def test_update_needs_a_change(service):
    task = service.add("T")
    with pytest.raises(ValueError, match="No fields to update"):
        service.update(task.id)


def test_clearing_the_start_date_clears_its_time(service):
    task = service.add("T", start_date=date(2026, 12, 1), due=date(2026, 12, 3))
    service.update(task.id, start_time=time(9, 0))
    assert service.update(task.id, start_date=None).start_time is None
