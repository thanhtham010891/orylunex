"""What the PM writes in the wiki: at once where nobody stands behind a page, and else once a person agreed."""

import pytest
from assistant_support import executor_of

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.core.acting import acting
from orylunex.proposals.models import State
from orylunex.services import build_services

WHY = "The stage moved"


@pytest.fixture
def people(db, tmp_path, clock):
    """The services of the web process: they run what is agreed."""
    files = tmp_path / "files"
    return build_services(db, files, clock=clock, executor=executor_of(db, files, clock))


@pytest.fixture
def alice(people):
    return actor_ref(people.actors.get(1))


@pytest.fixture
def approve(people, alice):
    def run(proposal_id):
        with acting(alice):
            return people.proposals.approve(proposal_id)

    return run


@pytest.fixture
def agreed(services, work):
    """A page a person wrote."""
    return lambda title, text="Text", **fields: services.wiki.add(work.id, title, text, **fields)


@pytest.fixture
def made(do):
    """A page of the PM, as its tool answers it."""
    return lambda title, **fields: do("write_page", project="WK", title=title, **fields)["page"]


def titles(services, work):
    return [(p.title, p.parent_id) for p in services.wiki.tree(work.id)]


def change(page, **fields):
    return {"page": page.id, "version": page.version, "why": WHY, **fields}


# ---------------- at once ----------------


def test_the_pm_makes_pages_where_it_says(services, do, made):
    how = made("How we ship")
    made("Words")
    first = made("Start", before=how["id"])
    below = made("Backups", below=how["id"], text="Each night", tags=["server"])
    made("Before backups", before=below["id"])
    order = [p["title"] for p in do("read_wiki", project="WK")["wiki"]["pages"]]
    assert order == ["Start", "How we ship", "Before backups", "Backups", "Words"]
    page = services.wiki.get(below["id"])
    assert (page.text, page.tags, page.edited_by["name"], page.agreed) == ("Each night", ["server"], "pm-bot", False)
    assert "agreed" not in first


def test_the_pm_changes_moves_and_trashes_what_nobody_stands_behind(services, do, work, made):
    how, words = made("How we ship"), made("Words", text="A - b")
    answer = do("write_page", page=words["id"], version=1, text="A - c", below=how["id"])["page"]
    assert answer == {"id": words["id"], "title": "Words", "version": 2, "below": how["id"]}
    assert services.wiki.get(words["id"]).text == "A - c"
    do("write_page", page=words["id"], version=2, below=None)
    assert services.wiki.get(words["id"]).parent_id is None
    with pytest.raises(ToolError, match="version is now 2"):
        do("write_page", page=words["id"], version=1, below=how["id"])
    do("write_page", page=words["id"], version=2, below=how["id"])
    assert do("trash_page", page=how["id"], version=1)["trashed"] == 2
    assert titles(services, work) == []


@pytest.mark.parametrize(
    "given",
    [
        {"title": "No place"},
        {"project": "WK"},
        {"project": "WK", "title": "A", "version": 1},
        {"page": 1, "title": "A"},
        {"page": 1, "version": 1},
        {"page": 1, "version": 1, "project": "WK", "title": "A"},
    ],
)
def test_a_page_is_named_and_says_what_changes(do, given):
    with pytest.raises(ToolError, match="Wrong input"):
        do("write_page", **given)


def test_the_rules_of_the_tree_hold_for_the_pm(do, made):
    above = None
    for n in range(4):
        above = made(f"Level {n}", **({"below": above} if above else {}))["id"]
    with pytest.raises(ToolError, match="at most 4 levels"):
        made("Level 5", below=above)


def test_a_teammate_writes_no_page(agent, add, services, work):
    page = services.wiki.add(work.id, "Words")
    agent.task = add("Of dev-bot", assignee_id=agent.agent.id).id
    session = agent.gateway.session(agent.credentials_on(agent.task))
    assert not {"write_page", "trash_page"} & {t.name for t in session.tools()}
    for tool, given in (
        ("write_page", {"project": "WK", "title": "Mine"}),
        ("trash_page", {"page": page.id, "version": 1}),
    ):
        with pytest.raises(ToolError):
            session.call(tool, given)
    assert titles(services, work) == [("Words", None)]


def test_nothing_is_written_while_the_agents_are_paused(services, do, work, made):
    page = made("Words")
    services.projects.set_agents_paused(work.id, True)
    with pytest.raises(ToolError, match="paused"):
        do("write_page", page=page["id"], version=1, title="Terms")


# ---------------- once a person agreed ----------------


@pytest.mark.parametrize(
    "fields", [{"title": "New"}, {"text": "New"}, {"tags": ["new"]}, {"text": "- [x] Lamps"}], ids=str
)
def test_a_change_of_a_page_a_person_stands_behind_waits(people, do, agreed, approve, alice, fields):
    page = agreed("Stage", "- [ ] Lamps")
    with pytest.raises(ToolError, match="`why`"):
        do("write_page", page=page.id, version=1, **fields)
    held = do("write_page", **change(page, **fields))
    assert (held["saved"], held["waits_for"]) == (False, "a person")
    assert people.wiki.get(page.id) == page
    assert do("read_wiki", page=page.id)["waiting"] == [{"proposal": held["proposal"], **fields}]
    assert approve(held["proposal"]).state == State.APPLIED
    after = people.wiki.get(page.id)
    ((name, value),) = fields.items()
    assert (getattr(after, name), after.agreed) == (value, True)
    assert "waiting" not in do("read_wiki", page=page.id)
    event = people.task_queries.history(page.id)[0][0]
    assert (event.actor["name"], event.changes["agreed_by"]["id"]) == ("pm-bot", alice["id"])


def test_who_agreed_stands_behind_the_new_text(people, do, agreed, approve, alice):
    page = agreed("Stage")
    approve(do("write_page", **change(page, text="Two rows"))["proposal"])
    after = people.wiki.get(page.id)
    assert (after.edited_by["name"], after.confirmed_by["id"]) == ("pm-bot", alice["id"])


def test_another_folder_waits_and_another_order_does_not(people, services, do, work, agreed, approve):
    stage, words = agreed("Stage"), agreed("Words")
    do("write_page", page=words.id, version=1, before=stage.id)
    assert titles(services, work) == [("Words", None), ("Stage", None)]
    held = do("write_page", **change(words, below=stage.id))["proposal"]
    shown = do("get_proposal", id=held)["changes"]
    assert [(c["act"], c["page"], c["fields"]) for c in shown] == [
        ("change_page", words.id, [{"name": "below", "after": "Stage"}])
    ]
    assert approve(held).state == State.APPLIED
    assert people.wiki.get(words.id).parent_id == stage.id


def test_trashing_a_folder_waits_for_any_page_in_it(people, do, made, services, work, approve):
    how = made("How we ship")
    inside = services.wiki.add(work.id, "Backups", parent_id=how["id"])
    held = do("trash_page", page=how["id"], version=1, why=WHY)["proposal"]
    assert do("read_wiki", page=inside.id)["waiting"] == [{"proposal": held, "trash": True}]
    assert [c["page"] for c in do("get_proposal", id=held)["changes"]] == [how["id"], inside.id]
    approve(held)
    assert titles(services, work) == []


def outdated_by(services, work, page, other):
    def file():
        services.attachments.add(page.id, "a.txt", b"A")

    wiki = services.wiki
    return {
        "its text": lambda: wiki.update(page.id, text="By a person"),
        "a file": file,
        "the trash": lambda: wiki.delete(page.id),
        "a page below": lambda: wiki.add(work.id, "Below", parent_id=page.id),
        "one moved below": lambda: wiki.move(other.id, page.id),
    }


@pytest.mark.parametrize("what", ["its text", "a file", "the trash", "a page below", "one moved below"])
def test_what_a_person_does_since_ends_a_proposal_to_trash_it(services, do, work, agreed, what):
    page, other = agreed("Stage"), agreed("Words")
    held = do("trash_page", page=page.id, version=1, why=WHY)["proposal"]
    outdated_by(services, work, page, other)[what]()
    ended = services.proposals.get(held)
    assert ended.state == State.VOID
    assert f"Page {page.id} was" in ended.reason
    assert do("my_work")["proposals"][0]["state"] == "void"


def test_who_stands_behind_a_page_ends_a_proposal_to_trash_it(services, people, do, work, made, alice):
    how = services.wiki.add(work.id, "How we ship")
    inside = made("Backups", below=how.id, text="Each night")
    held = do("trash_page", page=how.id, version=1, why=WHY)["proposal"]
    with acting(alice):
        people.wiki.confirm(inside["id"], 1)
    assert services.proposals.get(held).state == State.VOID


def test_a_page_that_comes_back_into_a_folder_ends_a_proposal_to_trash_it(services, do, work, agreed):
    how = agreed("How we ship")
    gone = agreed("Backups", parent_id=how.id)
    services.wiki.delete(gone.id)
    held = do("trash_page", page=how.id, version=how.version, why=WHY)["proposal"]
    services.wiki.restore(gone.id)
    assert services.proposals.get(held).state == State.VOID


@pytest.mark.parametrize("place", ["before", "below"])
def test_a_proposal_ends_with_the_page_it_names_as_its_place(services, do, work, agreed, place):
    above = agreed("How we ship")
    words = agreed("Words", parent_id=above.id if place == "below" else None)
    held = do("write_page", **change(words, text="New", **{place: above.id}))["proposal"]
    services.wiki.move(words.id, None)
    services.wiki.delete(above.id)
    assert services.proposals.get(held).state == State.VOID
    assert do("read_wiki", page=words.id)["page"]["text"] == "Text"


def test_another_order_proposed_with_a_change_is_shown(services, do, work, agreed, approve):
    stage, words = agreed("Stage"), agreed("Words")
    held = do("write_page", **change(words, title="Terms", before=stage.id))["proposal"]
    (shown,) = do("get_proposal", id=held)["changes"]
    assert shown["fields"][1] == {"name": "before", "after": "Stage"}
    approve(held)
    assert titles(services, work) == [("Terms", None), ("Stage", None)]


def test_the_folder_named_again_with_a_change_keeps_the_order(services, do, work, made):
    first = made("First")
    made("Second")
    do("write_page", page=first["id"], version=1, title="Still first", below=None)
    assert titles(services, work) == [("Still first", None), ("Second", None)]


def test_of_two_moves_below_each_other_the_second_is_refused(services, do, agreed, approve):
    a, b = agreed("A"), agreed("B")
    one = do("write_page", **change(a, below=b.id))["proposal"]
    two = do("write_page", **change(b, below=a.id))["proposal"]
    assert [approve(one).state, approve(two).state] == [State.APPLIED, State.VOID]
    assert services.wiki.get(b.id).parent_id is None


def test_a_change_ends_only_with_a_change_of_the_same(services, people, do, agreed, approve):
    page = agreed("Stage")
    title = do("write_page", **change(page, title="The stage"))["proposal"]
    text = do("write_page", **change(page, text="Two rows"))["proposal"]
    services.wiki.update(page.id, tags=["hall"])
    assert approve(title).state == State.APPLIED
    assert services.proposals.get(text).waits
    services.wiki.update(page.id, text="Three rows")
    assert services.proposals.get(text).reason == f"The text of page {page.id} changed since"


def test_the_same_proposed_again_takes_the_place_of_the_first(do, agreed):
    page = agreed("Stage")
    first = do("write_page", **change(page, text="Two rows"))["proposal"]
    second = do("write_page", **change(page, text="Three rows"))
    assert second["replaces"] == [first]
    assert do("trash_page", page=page.id, version=1, why=WHY)["replaces"] == [second["proposal"]]


def test_a_title_agreed_to_is_no_word_for_a_text_nobody_stands_behind(services, people, do, made, approve, alice):
    made_page = made("Stage", text="Long")
    with acting(alice):
        people.wiki.confirm(made_page["id"], 1)
    held = do("write_page", page=made_page["id"], version=1, title="The stage", why=WHY)["proposal"]
    with acting(alice):
        people.wiki.take_back(made_page["id"])
    assert approve(held).state == State.APPLIED
    assert not people.wiki.get(made_page["id"]).agreed


def test_a_page_outside_is_refused_as_one_that_does_not_exist(services, do):
    other = services.wiki.add(services.projects.add("Elsewhere").id, "Zebra")
    for tool, given in (
        ("write_page", {"title": "Mine"}),
        ("trash_page", {}),
    ):
        texts = []
        for number in (other.id, 999):
            with pytest.raises(ToolError) as refused:
                do(tool, page=number, version=1, **given)
            texts.append(str(refused.value).replace(str(number), "N"))
        assert texts[0] == texts[1]
    for place in ("below", "before"):
        with pytest.raises(ToolError, match="not found"):
            do("write_page", project="WK", title="Mine", **{place: other.id})
