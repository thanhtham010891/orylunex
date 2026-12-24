import itertools

import pytest

from orylunex.dependencies.service import (
    MAX_BLOCKERS_PER_TASK,
    BlockedTaskError,
    DependencyCycleError,
    DependencyExistsError,
    DependencyNotFoundError,
    DependencyService,
)
from orylunex.tasks.lookup import TaskNotFoundError


@pytest.fixture
def deps(dependency_repo, repo, event_repo, clock):
    return DependencyService(dependency_repo, repo, event_repo, clock=clock)


def ids(tasks):
    return [t.id for t in tasks]


def test_add_and_list_both_directions(service, deps):
    a, b = service.add("Design"), service.add("Build")
    assert deps.add(b.id, a.id).id == a.id

    assert ids(deps.list(b.id)[0]) == [a.id]
    assert ids(deps.list(a.id)[1]) == [b.id]


def test_lists_the_newest_tasks_it_blocks_but_moves_them_all(service, deps, dependency_repo, monkeypatch):
    monkeypatch.setattr("orylunex.dependencies.service.MAX_BLOCKING_LISTED", 3)
    blocker = service.add("Blocker")
    waiting = [service.add(f"Waiting {i}") for i in range(5)]
    for task in waiting:
        deps.add(task.id, blocker.id)
    assert ids(deps.list(blocker.id)[1]) == ids(reversed(waiting[2:]))
    assert len(dependency_repo.dependents(blocker.id)) == 5


def test_cannot_complete_while_blocker_is_open(service, deps):
    a, b = service.add("Design"), service.add("Build")
    deps.add(b.id, a.id)

    with pytest.raises(BlockedTaskError) as err:
        service.complete(b.id)

    assert err.value.data["blockers"] == [{"id": a.id, "title": "Design"}]
    assert service.get(b.id).done is False
    service.complete(a.id)
    assert service.complete(b.id).done is True


def test_a_done_task_is_not_given_an_unfinished_blocker(service, deps):
    """It cannot be Done until its blockers are."""
    done, open_task, finished = service.add("Shipped"), service.add("Later"), service.add("Earlier")
    service.complete(done.id)
    with pytest.raises(BlockedTaskError, match="reopen it first") as err:
        deps.add(done.id, open_task.id)
    assert err.value.data["blockers"] == [{"id": open_task.id, "title": "Later"}]
    assert deps.list(done.id)[0] == []
    service.complete(finished.id)
    assert deps.add(done.id, finished.id).id == finished.id


def test_the_refusal_names_the_blockers_by_id_and_lists_their_titles_apart(service, deps):
    """The message may reach an assistant kept to one project, and a blocker can be in another."""
    a, b = service.add("Secret plan"), service.add("Build")
    deps.add(b.id, a.id)
    with pytest.raises(BlockedTaskError) as err:
        service.complete(b.id)
    assert str(err.value) == f"Task {b.id} is blocked by unfinished task(s): #{a.id}"
    assert err.value.data["blockers"] == [{"id": a.id, "title": "Secret plan"}]


def test_other_fields_can_change_while_blocked(service, deps):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    assert service.update(b.id, title="B2").title == "B2"


def test_reopening_a_blocker_does_not_reopen_dependents(service, deps):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    service.complete(a.id)
    service.complete(b.id)
    assert service.reopen(a.id).done is False
    assert service.get(b.id).done is True


def test_trashed_blocker_does_not_block_and_comes_back_on_restore(service, deps):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    service.delete(a.id)

    assert deps.list(b.id)[0] == []
    assert deps.blocker_counts([a.id, b.id]) == {}

    service.restore(a.id)
    assert ids(deps.list(b.id)[0]) == [a.id]
    with pytest.raises(BlockedTaskError):
        service.complete(b.id)


def test_purged_blocker_removes_the_link(service, deps, dependency_repo):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    service.delete(a.id)
    service.purge(a.id)
    assert dependency_repo.count_blockers(b.id) == 0


def test_blocker_counts(service, deps):
    a, b, c = service.add("A"), service.add("B"), service.add("C")
    deps.add(c.id, a.id)
    deps.add(c.id, b.id)
    service.complete(a.id)
    assert deps.blocker_counts([a.id, b.id, c.id]) == {c.id: {"total": 2, "open": 1}}


def test_self_dependency_is_rejected(service, deps):
    a = service.add("A")
    with pytest.raises(ValueError, match="itself"):
        deps.add(a.id, a.id)


def test_duplicate_dependency_is_rejected(service, deps):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    with pytest.raises(DependencyExistsError):
        deps.add(b.id, a.id)


@pytest.mark.parametrize("length", [2, 3, 5])
def test_cycles_are_rejected(service, deps, length):
    chain = [service.add(f"T{i}") for i in range(length)]
    for prev, nxt in itertools.pairwise(chain):
        deps.add(nxt.id, prev.id)  # T1 blocked by T0, T2 by T1, ...

    with pytest.raises(DependencyCycleError):
        deps.add(chain[0].id, chain[-1].id)


def test_cycle_through_trashed_task_is_rejected(service, deps):
    a, b, c = service.add("A"), service.add("B"), service.add("C")
    deps.add(b.id, a.id)
    deps.add(c.id, b.id)
    service.delete(b.id)
    with pytest.raises(DependencyCycleError):
        deps.add(a.id, c.id)


def test_diamond_is_not_a_cycle(service, deps):
    a, b, c, d = (service.add(x) for x in "ABCD")
    deps.add(b.id, a.id)
    deps.add(c.id, a.id)
    deps.add(d.id, b.id)
    deps.add(d.id, c.id)
    assert ids(deps.list(d.id)[0]) == [b.id, c.id]


def test_missing_or_trashed_blocker_is_invalid(service, deps):
    a, b = service.add("A"), service.add("B")
    service.delete(b.id)
    with pytest.raises(ValueError, match="not found"):
        deps.add(a.id, b.id)
    with pytest.raises(ValueError, match="not found"):
        deps.add(a.id, 999)


def test_trashed_task_has_no_dependencies(service, deps):
    a, b = service.add("A"), service.add("B")
    service.delete(a.id)
    with pytest.raises(TaskNotFoundError):
        deps.list(a.id)
    with pytest.raises(TaskNotFoundError):
        deps.add(a.id, b.id)


def test_blocker_limit(service, deps):
    task = service.add("Main")
    for i in range(MAX_BLOCKERS_PER_TASK):
        deps.add(task.id, service.add(f"B{i}").id)
    with pytest.raises(ValueError, match="at most"):
        deps.add(task.id, service.add("One more").id)


def test_remove(service, deps):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    deps.remove(b.id, a.id)
    assert deps.list(b.id)[0] == []
    with pytest.raises(DependencyNotFoundError):
        deps.remove(b.id, a.id)


def test_links_are_recorded_without_version_bump(service, deps, queries):
    a, b = service.add("A"), service.add("B")
    deps.add(b.id, a.id)
    deps.remove(b.id, a.id)

    events, _ = queries.history(b.id)
    assert [(e.type, e.changes) for e in reversed(events)][1:] == [
        ("dependency_added", {"task": {"id": a.id, "title": "A"}}),
        ("dependency_removed", {"task": {"id": a.id, "title": "A"}}),
    ]
    assert service.get(b.id).version == 1


def test_blocker_in_progress_still_blocks(service, deps):
    a, b = service.add("Design"), service.add("Build")
    deps.add(b.id, a.id)
    service.update(a.id, status="in_progress")
    assert deps.blocker_counts([b.id])[b.id] == {"total": 1, "open": 1}
    with pytest.raises(BlockedTaskError):
        service.complete(b.id)


def test_blocked_task_can_be_started_but_not_finished(service, deps):
    a, b = service.add("Design"), service.add("Build")
    deps.add(b.id, a.id)
    assert service.update(b.id, status="in_progress").status.value == "in_progress"
    with pytest.raises(BlockedTaskError):
        service.update(b.id, status="done")


def test_a_task_not_saved_yet_is_never_blocked(deps):
    from orylunex.tasks.models import Task

    deps.check_not_blocked(Task(id=None, title="Draft"))  # no error
