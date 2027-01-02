"""Pages in the trash: what goes together, and where it comes back."""

from datetime import timedelta

import pytest

from orylunex.core.errors import InvalidError, NotFoundError


@pytest.fixture
def branch(wiki, project):
    """Guide > (Deploy > Staging, Backups), by title."""
    guide = wiki.add(project, "Guide")
    deploy = wiki.add(project, "Deploy", parent_id=guide.id)
    staging = wiki.add(project, "Staging", parent_id=deploy.id)
    backups = wiki.add(project, "Backups", parent_id=guide.id)
    return {p.title: p.id for p in (guide, deploy, staging, backups)}


ALL = ["Guide", "  Deploy", "    Staging", "  Backups"]


def test_a_branch_goes_and_comes_back_as_one(wiki, branch, titles, services):
    wiki.delete(branch["Guide"])
    assert titles() == []
    assert [(p.title, p.pages) for p in wiki.trash(10)] == [("Guide", 4), ("Deploy", 2), ("Staging", 1), ("Backups", 1)]
    assert wiki.trash_count() == 4
    wiki.restore(branch["Guide"])
    assert titles() == ALL
    assert wiki.trash_count() == 0
    events = services.task_queries.history(branch["Staging"])[0]
    with_guide = {"with": {"id": branch["Guide"], "title": "Guide"}}
    assert [(e.type, e.changes) for e in events][:2] == [("restored", with_guide), ("trashed", with_guide)]


def test_what_was_trashed_before_stays(wiki, branch, titles):
    wiki.delete(branch["Staging"])
    wiki.delete(branch["Guide"])
    wiki.restore(branch["Guide"])
    assert titles() == ["Guide", "  Deploy", "  Backups"]
    wiki.restore(branch["Staging"])
    assert titles() == ALL


def test_one_folder_out_of_a_trashed_branch(wiki, branch, titles):
    wiki.delete(branch["Guide"])
    wiki.restore(branch["Deploy"])
    assert titles() == ["Deploy", "  Staging"]  # what was above is in the trash
    wiki.restore(branch["Guide"])
    assert sorted(titles()) == sorted(["Deploy", "  Staging", "Guide", "  Backups"])


def test_one_folder_of_a_trashed_branch_is_deleted_for_good(wiki, branch, titles, db):
    wiki.delete(branch["Guide"])
    wiki.purge(branch["Deploy"])
    wiki.restore(branch["Guide"])
    assert titles() == ["Guide", "  Backups"]
    assert db.query("SELECT COUNT(*) FROM contents")[0][0] == 2
    with pytest.raises(NotFoundError):
        wiki.restore(branch["Staging"])


def test_a_page_whose_parent_is_gone_comes_back_at_the_top(wiki, branch, titles):
    wiki.delete(branch["Staging"])
    wiki.delete(branch["Deploy"])
    wiki.purge(branch["Deploy"])
    wiki.restore(branch["Staging"])
    assert titles() == ["Guide", "  Backups", "Staging"]


def test_a_branch_that_would_be_too_deep_comes_back_at_the_top(wiki, project, branch, titles):
    wiki.delete(branch["Deploy"])
    above = wiki.add(project, "Above")
    between = wiki.add(project, "Between", parent_id=above.id)
    wiki.move(branch["Guide"], between.id)
    wiki.restore(branch["Deploy"])
    assert titles() == ["Above", "  Between", "    Guide", "      Backups", "Deploy", "  Staging"]


def test_only_what_is_in_the_trash_is_restored_or_deleted_for_good(wiki, branch, project, services):
    task = services.tasks.add("Task", project_id=project)
    services.tasks.delete(task.id)
    for refused in (wiki.restore, wiki.purge):
        for number in (branch["Guide"], task.id, 999):
            with pytest.raises(NotFoundError):
                refused(number)
    wiki.delete(branch["Guide"])
    for refused in (wiki.get, wiki.delete, wiki.take_back):
        with pytest.raises(NotFoundError):
            refused(branch["Staging"])


def test_a_page_in_the_trash_is_no_task_there(wiki, branch, services):
    wiki.delete(branch["Guide"])
    assert services.task_queries.trash() == []
    assert services.task_queries.trash_count() == 0
    for refused in (services.tasks.restore, services.tasks.purge):
        with pytest.raises(NotFoundError):
            refused(branch["Guide"])


def test_emptying_the_trash_takes_the_pages(wiki, branch, project, services, titles):
    services.tasks.delete(services.tasks.add("Task", project_id=project).id)
    wiki.delete(branch["Deploy"])
    assert services.tasks.empty_trash() == 3
    assert wiki.trash_count() == 0
    assert titles() == ["Guide", "  Backups"]


def test_expired_pages_go_with_their_branch(wiki, branch, clock, titles):
    wiki.delete(branch["Deploy"])
    clock.now += timedelta(days=20)
    wiki.delete(branch["Guide"])
    clock.now += timedelta(days=11)
    assert wiki.trash_count() == 2  # not listed any more, though not deleted yet
    with pytest.raises(NotFoundError):
        wiki.restore(branch["Deploy"])
    assert wiki.purge_expired() == 2
    wiki.restore(branch["Guide"])
    assert titles() == ["Guide", "  Backups"]


def test_the_pages_of_a_deleted_project(wiki, branch, project, services, titles):
    alone = wiki.add(project, "Alone")
    wiki.delete(branch["Staging"])
    tasks = services.tasks.add("Task", project_id=project)
    services.projects.delete(project)
    assert {(p.title, p.pages, p.project_id) for p in wiki.trash(10)} == {
        ("Guide", 3, None),
        ("Deploy", 1, None),
        ("Backups", 1, None),
        ("Staging", 1, None),
        ("Alone", 1, None),
    }
    assert [t.id for t in services.task_queries.trash()] == [tasks.id]
    with pytest.raises(InvalidError, match="choose the project"):
        wiki.restore(branch["Guide"])
    with pytest.raises(NotFoundError):
        wiki.restore(branch["Guide"], 999)
    other = services.projects.add("Other").id
    wiki.add(other, "There already")
    wiki.restore(branch["Guide"], other)
    assert titles(other) == ["There already", "Guide", "  Deploy", "  Backups"]
    wiki.restore(branch["Staging"], other)
    assert titles(other) == ["There already", "Guide", "  Deploy", "    Staging", "  Backups"]
    third = services.projects.add("Third").id
    wiki.restore(alone.id, third)
    assert titles(third) == ["Alone"]


def test_a_page_does_not_leave_its_project(wiki, branch, services):
    wiki.delete(branch["Guide"])
    with pytest.raises(InvalidError, match="cannot leave"):
        wiki.restore(branch["Guide"], services.projects.add("Other").id)


def test_many_pages_go_for_good_in_few_transactions(wiki, project, services, monkeypatch):
    """Between two transactions the purge waits, so one for each page would take minutes."""
    waits = []
    monkeypatch.setattr("orylunex.core.trash.time.sleep", waits.append)
    for i in range(150):
        wiki.delete(wiki.add(project, f"Page {i}").id)
    assert services.tasks.empty_trash() == 150
    assert len(waits) <= 3
    assert wiki.trash_count() == 0
