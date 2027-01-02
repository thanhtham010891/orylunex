"""The tree of a project: where pages are made and moved, and its limits."""

import pytest

from orylunex.core.errors import InvalidError, NotFoundError
from orylunex.wiki import service as wiki_service


def test_pages_are_made_in_their_place(wiki, project, titles):
    first = wiki.add(project, "First")
    last = wiki.add(project, "Last")
    wiki.add(project, "Middle", before=last.id)
    wiki.add(project, "Second", after=first.id)
    child = wiki.add(project, "Child", parent_id=first.id)
    wiki.add(project, "Older child", parent_id=first.id, before=child.id)
    assert titles() == ["First", "  Older child", "  Child", "Second", "Middle", "Last"]


def test_a_branch_moves_as_one_and_its_version_stays(wiki, project, titles, services):
    a, b = wiki.add(project, "A"), wiki.add(project, "B")
    child = wiki.add(project, "A1", parent_id=a.id)
    wiki.add(project, "A2", parent_id=child.id)
    moved = wiki.move(child.id, b.id)
    assert titles() == ["A", "B", "  A1", "    A2"]
    assert moved.version == child.version
    wiki.move(child.id, None, before=a.id)
    assert titles() == ["A1", "  A2", "A", "B"]
    events, _ = services.task_queries.history(child.id)
    assert [e.changes for e in events if e.type == "moved"] == [
        {"parent": {"from": {"id": b.id, "title": "B"}, "to": None}},
        {"parent": {"from": {"id": a.id, "title": "A"}, "to": {"id": b.id, "title": "B"}}},
    ]


def test_sorting_among_siblings_is_no_event(wiki, project, titles, services):
    a, b = wiki.add(project, "A"), wiki.add(project, "B")
    wiki.move(b.id, None, before=a.id)
    wiki.move(b.id, None, after=a.id)
    wiki.move(a.id, None)
    assert titles() == ["B", "A"]
    assert services.task_queries.history(b.id)[1] == 1  # made


def test_places_that_are_refused(wiki, project, services):
    a = wiki.add(project, "A")
    child = wiki.add(project, "A1", parent_id=a.id)
    elsewhere = wiki.add(services.projects.add("Other").id, "Elsewhere")
    task = services.tasks.add("Task", project_id=project)
    for parent in (a.id, child.id):
        with pytest.raises(InvalidError, match="below itself"):
            wiki.move(a.id, parent)
    for parent in (elsewhere.id, task.id, 999):
        with pytest.raises(InvalidError, match="no longer there"):
            wiki.move(child.id, parent)
    for anchor in (child.id, elsewhere.id, a.id, task.id):  # of another level, project, itself, no page
        with pytest.raises(InvalidError, match="no longer there"):
            wiki.move(a.id, None, before=anchor)
    with pytest.raises(InvalidError, match="either"):
        wiki.add(project, "B", before=a.id, after=a.id)
    with pytest.raises(NotFoundError):
        wiki.add(999, "Nowhere")
    assert len(wiki.tree(project)) == 2  # what was refused made nothing


def test_a_tree_has_four_levels(wiki, project):
    above = None
    chain = []
    for title in ("One", "Two", "Three", "Four"):
        above = wiki.add(project, title, parent_id=above).id
        chain.append(above)
    with pytest.raises(InvalidError, match="4 levels"):
        wiki.add(project, "Five", parent_id=above)
    top = wiki.add(project, "Top")
    with pytest.raises(InvalidError, match="4 levels"):
        wiki.move(chain[0], top.id)
    wiki.move(chain[1], top.id)  # three levels below one
    with pytest.raises(InvalidError, match="4 levels"):
        wiki.move(top.id, chain[0])


def test_a_wiki_has_room_for_so_many_pages(wiki, project, services, monkeypatch):
    monkeypatch.setattr(wiki_service, "MAX_PAGES", 2)
    first = wiki.add(project, "One")
    wiki.add(project, "Two")
    with pytest.raises(InvalidError, match="room"):
        wiki.add(project, "Three")
    wiki.delete(first.id)
    wiki.add(project, "Three")
    with pytest.raises(InvalidError, match="room"):
        wiki.restore(first.id)
    wiki.add(services.projects.add("Other").id, "Its own room")


def test_search_reads_titles_and_texts(wiki, project, services):
    wiki.add(project, "Backups", "Every night")
    page = wiki.add(project, "Servers", "How BACKUPS are kept")
    wiki.delete(wiki.add(project, "Old backups").id)
    services.tasks.add("Check backups", project_id=project)
    wiki.add(services.projects.add("Other").id, "Backups")
    assert [f.page.title for f in wiki.search(project, "backups", 10)[0]] == ["Backups", "Servers"]
    assert [f.page.id for f in wiki.search(project, "backups are", 10)[0]] == [page.id]
    assert wiki.search(project, "  ", 10) == ([], 0)


def test_words_typed_without_accents_are_found_with_any(wiki, project):
    seats = wiki.add(project, "Sơ đồ ghế", "Ghế nhỏ quá thì khách bấm nhầm.")
    other = wiki.add(project, "Khách", "Để ý sơ đồ ghế.")

    def ids(words):
        return [f.page.id for f in wiki.search(project, words, 10)[0]]

    assert ids("so do ghe") == ids("SƠ ĐỒ") == [seats.id, other.id]
    assert ids("sơ dồ") == []
    assert wiki.search(project, "bam nham", 10)[0][0].text == "Ghế nhỏ quá thì khách bấm nhầm."
