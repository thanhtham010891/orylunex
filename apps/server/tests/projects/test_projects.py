import unicodedata
from dataclasses import replace
from datetime import date, timedelta

import pytest

from orylunex.core.errors import ConflictError
from orylunex.core.sqlfuncs import count_queries
from orylunex.history.models import KEPT_BRIEFS
from orylunex.projects.service import (
    MAX_PROJECT_DESCRIPTION_LENGTH,
    MAX_PROJECT_NAME_LENGTH,
    DuplicateNameError,
    ProjectNotFoundError,
    TextNotKeptError,
)
from orylunex.tasks.fields import MAX_DESCRIPTION_LENGTH
from orylunex.tasks.models import ANY_PROJECT, TaskSearch

# ---------- create / read ----------


def test_add_project(project_service, clock):
    project = project_service.add("  Website  ", description=" Redesign ", color="teal")
    assert project.id == 1
    assert (project.name, project.description, project.color) == ("Website", "Redesign", "teal")
    assert project.created_at == project.updated_at == clock.now
    assert project_service.get(1) == project


@pytest.mark.parametrize("name", ["", "   ", "x" * (MAX_PROJECT_NAME_LENGTH + 1)])
def test_add_rejects_invalid_name(project_service, name):
    with pytest.raises(ValueError):
        project_service.add(name)


def test_a_description_is_as_long_as_a_tasks(project_service):
    """A project's description holds as much as a task's."""
    assert MAX_PROJECT_DESCRIPTION_LENGTH == MAX_DESCRIPTION_LENGTH == 50000
    project = project_service.add("P", description="x" * 50000)
    assert len(project.description) == 50000
    with pytest.raises(ValueError, match="Description"):
        project_service.add("Q", description="x" * 50001)
    with pytest.raises(ValueError, match="Description"):
        project_service.update(project.id, project.version, description="x" * 50001)


def test_add_rejects_unknown_color(project_service):
    with pytest.raises(ValueError, match="Color"):
        project_service.add("P", color="black")


def test_names_are_unique_case_insensitive(project_service):
    project_service.add("Home")
    with pytest.raises(ConflictError, match='"Home" already exists'):
        project_service.add("home")


def test_names_are_unique_case_insensitive_beyond_ascii(project_service):
    project_service.add("Đồ án")
    other = project_service.add("Khác")
    with pytest.raises(DuplicateNameError):
        project_service.add("đồ án")
    with pytest.raises(DuplicateNameError):
        project_service.update(other.id, name="ĐỒ ÁN")
    assert project_service.add("Do an").name == "Do an"  # accents count


def test_names_written_with_combining_accents_are_the_same_names(project_service):
    """ "Kế hoạch" pasted from some apps has its accents as separate characters (NFD): it looks the same, so it is the
    same name, whichever form came first."""
    composed, decomposed = unicodedata.normalize("NFC", "Kế hoạch"), unicodedata.normalize("NFD", "Kế hoạch")
    assert composed != decomposed
    project_service.add(composed)
    with pytest.raises(DuplicateNameError):
        project_service.add(decomposed)
    with pytest.raises(DuplicateNameError):
        project_service.add(unicodedata.normalize("NFD", "KẾ HOẠCH"))
    other = project_service.add(unicodedata.normalize("NFD", "Đồ án"))
    with pytest.raises(DuplicateNameError):
        project_service.update(project_service.add("Khác").id, name=unicodedata.normalize("NFC", "đồ án"))
    assert project_service.update(other.id, name=unicodedata.normalize("NFC", "Đồ án")).name == "Đồ án"


def test_the_case_of_a_name_beyond_ascii_can_change(project_service):
    project = project_service.add("đồ án")
    assert project_service.update(project.id, name="Đồ án").name == "Đồ án"


def test_projects_whose_names_already_clash_can_still_be_edited(project_service, project_repo, clock):
    """Names that differ only in the case of an accented letter were accepted before."""
    first = project_service.add("Đồ án")
    second = project_repo.add(replace(first, id=None, name="đồ án", code="DOAN-2"))
    for project in (first, second):
        saved = project_service.update(project.id, name=project.name, description="Edited")
        assert (saved.name, saved.description) == (project.name, "Edited")
    with pytest.raises(DuplicateNameError):  # a new name must not clash, whichever of the two rows is found first
        project_service.update(first.id, name="ĐỒ ÁN")
    assert project_service.update(second.id, name="Luận văn").name == "Luận văn"


def test_list_sorted_by_name(project_service):
    for name in ["beta", "Alpha", "gamma"]:
        project_service.add(name)
    assert [p.name for p in project_service.list()] == ["Alpha", "beta", "gamma"]


def test_get_unknown_raises(project_service):
    with pytest.raises(ProjectNotFoundError):
        project_service.get(1)


# ---------- update ----------


def test_update_project(project_service, clock):
    project = project_service.add("Old", color="red")
    clock.now += timedelta(minutes=5)
    updated = project_service.update(project.id, name="New", color="green")
    assert (updated.name, updated.color, updated.description) == ("New", "green", "")
    assert updated.updated_at == clock.now
    assert updated.created_at == project.created_at


def test_update_can_keep_own_name_with_different_case(project_service):
    project = project_service.add("Work")
    assert project_service.update(project.id, name="WORK").name == "WORK"


def test_update_rejects_name_of_another_project(project_service):
    project_service.add("A")
    b = project_service.add("B")
    with pytest.raises(ConflictError):
        project_service.update(b.id, name="a")


def test_update_rejects_unknown_field(project_service):
    project = project_service.add("A")
    with pytest.raises(ValueError, match="Unknown field"):
        project_service.update(project.id, id=5)


# ---------- tasks in projects ----------


def test_task_can_belong_to_project(service, project_service):
    project = project_service.add("Work")
    task = service.add("Ship it", project_id=project.id)
    assert service.get(task.id).project_id == project.id


def test_task_with_unknown_project_is_rejected(service):
    with pytest.raises(ValueError, match="Project 42 not found"):
        service.add("T", project_id=42)


def test_file_an_inbox_task_in_a_project_but_never_move_it_out(service, project_service):
    a = project_service.add("A")
    b = project_service.add("B")
    task = service.add("T")
    assert service.update(task.id, project_id=a.id).project_id == a.id
    for target in (b.id, None):
        with pytest.raises(ValueError):
            service.update(task.id, project_id=target)


def test_query_and_stats_filter_by_project(service, project_service, queries):
    work = project_service.add("Work")
    service.add("In work", project_id=work.id)
    done = service.add("Done in work", project_id=work.id)
    service.complete(done.id)
    service.add("In inbox", due=date(2020, 1, 1))

    todo, _, _, done_status = project_service.statuses(work.id)
    assert [t.title for t in queries.query(TaskSearch(project=work.id))] == ["In work", "Done in work"]
    assert [t.title for t in queries.query(TaskSearch(project=None))] == ["In inbox"]
    assert len(queries.query(TaskSearch(project=ANY_PROJECT))) == 3
    assert queries.stats(today=date(2026, 1, 1), project=work.id) == {
        "total": 2,
        "open": 1,
        "in_progress": 0,
        "pending": 0,
        "done": 1,
        "missed": 0,
        "skipped": 0,
        "percent_done": 50,
        "overdue": 0,
        "by_status": {todo.id: 1, done_status.id: 1},
    }
    assert queries.stats(today=date(2026, 1, 1), project=None)["overdue"] == 1


def test_task_counts(service, project_service):
    a = project_service.add("A")
    b = project_service.add("B")
    service.add("1", project_id=a.id)
    t = service.add("2", project_id=a.id)
    service.complete(t.id)
    assert project_service.task_counts() == {
        a.id: {"task_count": 2, "unfinished_count": 1},
        b.id: {"task_count": 0, "unfinished_count": 0},
    }


# ---------- delete ----------


def test_delete_project_trashes_its_tasks(service, project_service, queries):
    project = project_service.add("Temp")
    task = service.add("Survivor", project_id=project.id)

    project_service.delete(project.id)

    assert [t.id for t in queries.trash()] == [task.id]
    with pytest.raises(ProjectNotFoundError):
        project_service.get(project.id)


def test_delete_project_with_tasks(service, project_service, queries):
    project = project_service.add("Temp")
    service.add("Goes away", project_id=project.id)
    other = service.add("Stays")

    project_service.delete(project.id)

    assert [t.id for t in queries.tasks] == [other.id]


def test_delete_unknown_project_raises(project_service):
    with pytest.raises(ProjectNotFoundError):
        project_service.delete(99)


def test_deleting_a_project_writes_the_events_of_its_tasks_in_one_statement(services, event_repo):
    """As many statements for many tasks as for a few: a large project does not hold the write lock for seconds."""

    def delete(size):
        project = services.projects.add(f"P{size}")
        ids = [services.tasks.add(f"T{n}", project_id=project.id).stored_id for n in range(size)]
        with count_queries() as count:
            services.projects.delete(project.id)
        return count.statements, ids, project

    few, _, _ = delete(2)
    many, ids, project = delete(30)
    assert many == few
    for task_id in ids:
        [event] = event_repo.list(task_id, 10, only=("trashed",))
        assert event.changes == {"reason": "project_deleted", "project": {"id": project.id, "name": "P30"}}


# ---------- who changed the description ----------


def _brief_changes(project_service, project_id):
    events, total = project_service.history(project_id)
    assert total == len(events)
    return [(e.type, e.changes["description"], e.actor and e.actor["name"]) for e in events]


def test_each_change_of_the_description_is_recorded_with_its_lengths_and_author(project_service, db, clock):
    from orylunex.core.acting import acting

    with db.transaction() as tx:
        lan = tx.execute("INSERT INTO actors (name, kind, created_at) VALUES ('Lan', 'human', '')").lastrowid
    project = project_service.add("P", description="Build it")
    project_service.add("Q")  # made without one: nothing to record
    with acting({"id": lan, "name": "Lan", "kind": "human"}):
        project_service.update(project.id, description="Build it twice")
        project_service.update(project.id, color="red")  # not the description: not recorded
        project_service.update(project.id, description="Build it twice")  # unchanged: not recorded
    assert _brief_changes(project_service, project.id) == [
        ("brief_changed", {"from": 8, "to": 14}, "Lan"),
        ("brief_changed", {"from": 0, "to": 8}, "Me"),  # by nobody (the command line): read as the first admin's
    ]
    assert project_service.last_brief_change(project.id).created_at == clock.now
    assert _brief_changes(project_service, 2) == []
    assert project_service.last_brief_change(2) is None


def test_the_history_of_the_description_is_paged_and_goes_with_its_project(project_service):
    project = project_service.add("P")
    for n in range(3):
        project_service.update(project.id, description="x" * (n + 1))
    events, total = project_service.history(project.id, limit=2, offset=1)
    assert (total, [e.changes["description"]["to"] for e in events]) == (3, [2, 1])
    with pytest.raises(ValueError):
        project_service.history(project.id, limit=0)
    project_service.delete(project.id)
    with pytest.raises(ProjectNotFoundError):
        project_service.history(project.id)


def test_a_refused_change_of_the_description_records_nothing(project_service):
    from orylunex.core.errors import VersionConflictError

    project = project_service.add("P")
    project_service.update(project.id, color="red")
    with pytest.raises(VersionConflictError):
        project_service.update(project.id, expected_version=1, description="Stale")
    assert project_service.history(project.id) == ([], 0)


def test_each_pause_and_resume_of_the_agents_is_recorded_once_with_its_author(project_service, db, clock):
    from orylunex.core.acting import acting
    from orylunex.core.errors import VersionConflictError

    with db.transaction() as tx:
        lan = tx.execute("INSERT INTO actors (name, kind, created_at) VALUES ('Lan', 'human', '')").lastrowid
    project = project_service.add("P", description="Build it")
    with acting({"id": lan, "name": "Lan", "kind": "human"}):
        paused = project_service.set_agents_paused(project.id, True, project.version)
        project_service.set_agents_paused(project.id, True, paused.version)  # it already is: not recorded
        with pytest.raises(VersionConflictError):
            project_service.set_agents_paused(project.id, False, project.version)
    project_service.set_agents_paused(project.id, False, paused.version)
    events, total = project_service.history(project.id)
    assert total == 3
    assert [(e.type, e.changes, e.actor and e.actor["name"]) for e in events] == [
        ("agents_resumed", {}, "Me"),  # by nobody (the command line): read as the first admin's
        ("agents_paused", {}, "Lan"),
        ("brief_changed", {"description": {"from": 0, "to": 8}}, "Me"),
    ]
    assert events[0].created_at == clock.now
    assert project_service.last_brief_change(project.id) == events[2]  # not who paused


# ---------- the old descriptions ----------


def _change_ids(project_service, project_id):
    """The changes of the description, oldest first."""
    events, _ = project_service.history(project_id, limit=100)
    return [e.id for e in reversed(events) if e.type == "brief_changed"]


def _forget(db, event_id):
    """The change as version 0.2.1 records it: without the text it replaced."""
    with db.transaction() as tx:
        tx.execute("UPDATE events SET changes = json_remove(changes, '$.before') WHERE id = ?", (event_id,))


def test_each_change_gives_the_description_before_and_after_it(project_service):
    project = project_service.add("P", description="Một “đầu”\n")
    project_service.update(project.id, description="Two")
    project_service.set_agents_paused(project.id, True)  # between two changes: not one of them
    project_service.update(project.id, description="")
    project_service.update(project.id, description="Four")
    wrote, second, removed, again = _change_ids(project_service, project.id)
    texts = {i: project_service.brief_texts(project.id, i) for i in (wrote, second, removed, again)}
    assert [(t.before, t.after) for t in texts.values()] == [
        ("", "Một “đầu”"),
        ("Một “đầu”", "Two"),
        ("Two", ""),
        ("", "Four"),
    ]


def test_the_history_says_which_texts_are_kept_and_never_gives_them(project_service, db):
    project = project_service.add("P", description="The secret")
    project_service.update(project.id, description="Two")
    project_service.update(project.id, description="Three")
    _forget(db, _change_ids(project_service, project.id)[2])
    events, _ = project_service.history(project.id)
    assert [(e.text_kept, e.changes) for e in events] == [
        (False, {"description": {"from": 3, "to": 5}}),
        (True, {"description": {"from": 10, "to": 3}}),
        (False, {"description": {"from": 0, "to": 10}}),
    ]
    assert "before" not in project_service.last_brief_change(project.id).changes


def test_a_text_that_was_not_kept_is_never_replaced_by_another_one(project_service, db):
    """Version 0.2.1 opened the database in between, and changed the description without keeping the text."""
    project = project_service.add("P", description="One")
    for text in ("Two", "Three", "Four"):
        project_service.update(project.id, description=text)
    _, to_two, to_three, to_four = _change_ids(project_service, project.id)
    _forget(db, to_three)
    texts = project_service.brief_texts(project.id, to_two)
    assert (texts.before, texts.after) == ("One", None)
    with pytest.raises(TextNotKeptError):
        project_service.brief_texts(project.id, to_three)
    texts = project_service.brief_texts(project.id, to_four)
    assert (texts.before, texts.after) == ("Three", "Four")


def test_only_the_newest_old_descriptions_of_each_project_are_kept(project_service):
    other = project_service.add("Q", description="Old")
    project_service.update(other.id, description="New")
    project = project_service.add("P", description="0")
    for n in range(1, KEPT_BRIEFS + 3):
        project_service.update(project.id, description=str(n))
    ids = _change_ids(project_service, project.id)[1:]  # the first one replaced nothing
    for lost in ids[:2]:
        with pytest.raises(TextNotKeptError):
            project_service.brief_texts(project.id, lost)
    texts = [project_service.brief_texts(project.id, i) for i in ids[2:]]
    assert [(t.before, t.after) for t in texts] == [(str(n), str(n + 1)) for n in range(2, KEPT_BRIEFS + 2)]
    assert project_service.history(project.id)[1] == KEPT_BRIEFS + 3  # who and when stay for all of them
    assert project_service.brief_texts(other.id, _change_ids(project_service, other.id)[1]).before == "Old"


def test_the_texts_of_a_project_are_read_only_as_its_own(project_service):
    project = project_service.add("P", description="One")
    project_service.update(project.id, description="Two")
    other = project_service.add("Q")
    change = _change_ids(project_service, project.id)[1]
    project_service.set_agents_paused(project.id, True)
    paused = project_service.history(project.id)[0][0].id
    for project_id, event_id in ((other.id, change), (project.id, paused), (project.id, 999)):
        with pytest.raises(TextNotKeptError):
            project_service.brief_texts(project_id, event_id)
    with pytest.raises(ProjectNotFoundError):
        project_service.brief_texts(99, change)
