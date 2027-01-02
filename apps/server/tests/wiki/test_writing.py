"""Who stands behind a page, and the texts that were replaced."""

import pytest

from orylunex.core.acting import acting
from orylunex.core.errors import ForbiddenError, InvalidError, NotFoundError, VersionConflictError
from orylunex.wiki import repository


def changes_of(services, page_id, kind="updated"):
    return [e.changes for e in services.task_queries.history(page_id, 100)[0] if e.type == kind]


def test_an_edit_keeps_the_old_text(wiki, project, services):
    page = wiki.add(project, "Prices", "First", ["money"])
    second = wiki.update(page.id, expected_version=page.version, text="Second text")
    wiki.update(page.id, title="All prices")
    third = wiki.update(page.id, text="Third", tags=["money", "rules"])
    assert (second.version, third.version) == (page.version + 1, page.version + 3)
    assert changes_of(services, page.id) == [
        {"tags": {"from": ["money"], "to": ["money", "rules"]}, "text": {"from": 11, "to": 5}},
        {"title": {"from": "Prices", "to": "All prices"}},
        {"text": {"from": 5, "to": 11}},
    ]
    newest, oldest = wiki.kept_texts(page.id)
    assert vars(wiki.text_change(page.id, oldest)) == {
        "text": "First",
        "before": "First",
        "after": "Second text",
    }
    assert vars(wiki.text_change(page.id, newest)) == {
        "text": "Second text",
        "before": "Second text",
        "after": "Third",
    }
    with pytest.raises(NotFoundError):
        wiki.text_change(page.id, newest + 100)


def test_an_edit_of_an_older_version_is_refused(wiki, project):
    page = wiki.add(project, "Prices")
    wiki.update(page.id, text="New")
    with pytest.raises(VersionConflictError) as refused:
        wiki.update(page.id, expected_version=page.version, text="Other")
    assert refused.value.current.text == "New"


def test_an_edit_that_changes_nothing_is_none(wiki, project, services):
    page = wiki.add(project, "Prices", "Text")
    assert wiki.update(page.id, title=" Prices ", text="Text ") == page
    assert changes_of(services, page.id) == []
    with pytest.raises(InvalidError):
        wiki.update(page.id)
    with pytest.raises(InvalidError):
        wiki.update(page.id, title=" ")
    with pytest.raises(InvalidError, match="A page can have"):
        wiki.update(page.id, tags=[f"t{i}" for i in range(11)])


def test_only_the_newest_old_texts_stay(wiki, project, monkeypatch):
    monkeypatch.setattr(repository, "KEPT_TEXTS", 3)
    page = wiki.add(project, "Page", "0")
    for n in range(1, 6):
        wiki.update(page.id, text=str(n))
    assert [wiki.text_change(page.id, e).text for e in wiki.kept_texts(page.id)] == ["4", "3", "2"]


def test_old_texts_have_a_size_in_all(wiki, project, monkeypatch):
    """Counted in bytes: these letters take three each."""
    monkeypatch.setattr(repository, "KEPT_BYTES", 100)
    page = wiki.add(project, "Page", "ế" * 20)
    wiki.update(page.id, text="ộ" * 20)
    assert len(wiki.kept_texts(page.id)) == 1
    wiki.update(page.id, text="ữ" * 50)
    assert len(wiki.kept_texts(page.id)) == 1
    wiki.update(page.id, text="end")  # one alone over the limit still stays
    assert [wiki.text_change(page.id, e).text for e in wiki.kept_texts(page.id)] == ["ữ" * 50]


def test_a_person_stands_behind_what_they_write(wiki, project, as_agent):
    with as_agent():
        page = wiki.add(project, "Limits", "Fifty at once")
    assert not page.agreed
    assert page.edited_by["name"] == "pm-bot"
    written = wiki.update(page.id, text="Fifty guests at once")
    assert written.agreed
    assert written.confirmed_by is None
    with as_agent():
        assert not wiki.update(page.id, text="Sixty").agreed
    assert not wiki.tree(project)[0].agreed


def test_a_person_confirms_what_an_agent_wrote(wiki, project, as_agent, services):
    with as_agent():
        page = wiki.add(project, "Limits", "Fifty")
        with pytest.raises(ForbiddenError):
            wiki.confirm(page.id, page.version)
    confirmed = wiki.confirm(page.id, page.version)
    assert confirmed.agreed
    assert confirmed.confirmed_by["kind"] == "human"
    assert confirmed.version == page.version
    assert wiki.tree(project)[0].agreed
    wiki.confirm(page.id, page.version)  # again: nothing more
    assert changes_of(services, page.id, "confirmed") == [{}]
    with as_agent(), pytest.raises(ForbiddenError):
        wiki.take_back(page.id)
    assert not wiki.take_back(page.id).agreed
    wiki.take_back(page.id)
    assert changes_of(services, page.id, "confirmation_removed") == [{}]


def test_what_is_confirmed_is_the_version_that_was_read(wiki, project, as_agent):
    with as_agent():
        page = wiki.add(project, "Limits", "Fifty")
        wiki.update(page.id, text="Sixty")
    with pytest.raises(VersionConflictError):
        wiki.confirm(page.id, page.version)


def test_an_edit_of_an_agent_takes_the_confirmation_away(wiki, project, as_agent, services):
    with as_agent():
        page = wiki.add(project, "Limits", "Fifty")
    wiki.confirm(page.id, None)
    with as_agent():
        services.attachments.add(page.id, "numbers.txt", b"50")
    page = wiki.get(page.id)
    assert not page.agreed
    assert page.confirmed_at is None


def test_ticking_a_box_is_not_writing(wiki, project, as_agent, services):
    with as_agent():
        page = wiki.add(project, "List", "- [ ] one\n- [ ] two")
    ticked = wiki.update(page.id, text="- [x] one\n- [ ] two")
    assert ticked.version == page.version + 1
    assert not ticked.agreed
    assert wiki.kept_texts(page.id) == []
    assert changes_of(services, page.id) == [{"text": {"from": 19, "to": 19, "ticked": True}}]
    wiki.confirm(page.id, ticked.version)
    with as_agent():
        assert wiki.update(page.id, text="- [x] one\n- [x] two").agreed


def test_files_are_an_edit_of_the_page(wiki, project, services):
    page = wiki.add(project, "Limits")
    files = services.attachments
    lan = {"id": 1, "name": "Me", "kind": "human"}
    with acting(lan):
        added, version = files.attach(page.id, files.store("a.txt", b"text"))
    assert version == page.version + 1
    assert added.added_by == lan
    assert files.list(page.id) == [added]
    assert files.delete(page.id, added.id) == version + 1
    assert wiki.get(page.id).version == version + 1
    task = services.tasks.add("Task", project_id=project)
    attached, version = files.attach(task.id, files.store("a.txt", b"text"))
    assert version is None
    assert services.tasks.get(task.id).version == task.version
    assert files.delete(task.id, attached.id) is None


def test_a_tick_is_no_part_of_another_change(wiki, project):
    page = wiki.add(project, "Steps", "- [ ] a")
    wiki.update(page.id, text="- [ ] a\nb")
    wiki.update(page.id, text="- [x] a\nb")
    wiki.update(page.id, text="- [x] a\nb\nc")
    last, first = (wiki.text_change(page.id, e) for e in wiki.kept_texts(page.id))
    assert (first.before, first.after) == ("- [ ] a", "- [ ] a\nb")
    assert (last.text, last.before, last.after) == ("- [x] a\nb", "- [ ] a\nb", "- [ ] a\nb\nc")


def test_an_agent_without_a_name_writes_no_page(wiki, project):
    with acting(None, "assistant"), pytest.raises(RuntimeError, match="Nobody"):
        wiki.add(project, "Mine")
    assert wiki.tree(project) == []


def test_a_list_and_a_page_agree_on_whether_a_person_stands_behind_it(wiki, project, as_agent):
    """The rule is written twice, in SQL for the lists."""
    with as_agent():
        made = [wiki.add(project, f"Page {i}") for i in range(3)]
    wiki.confirm(made[1].id, 1)
    wiki.update(made[2].id, text="By a person")
    listed = {p.id: p.agreed for p in wiki.tree(project)}
    assert listed == {p.id: wiki.get(p.id).agreed for p in made}
    assert list(listed.values()) == [False, True, True]
