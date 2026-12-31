"""What orbit asks the admins: written down, answered once, and kept until the team took the answer."""

import pytest

from orylunex.orbit.questions import QuestionClosedError
from orylunex.services import build_services

ABOUT = {"shown": "+x", "whole": True, "is_diff": True, "commits": [], "files": [".npmrc"], "command": "git diff"} | {
    "more_commits": 0,
    "more_files": 0,
    "undone": True,
}


def said(key="k", tasks=(1,), **more):
    return {"kind": "asks", "key": key, "tasks": list(tasks), "title": f"about {key}", "waits": True} | ABOUT | more


@pytest.fixture
def shop(services):
    return services.projects.add("Shop", code="SHP").id


@pytest.fixture
def asked(services):
    return services.orbit_questions


def test_it_is_open_once_however_often_it_is_said(asked, shop):
    assert asked.asks(shop, said()) is None and asked.asks(shop, said(title="now", tasks=[1, 2])) is None
    asked.asks(shop, {"key": "k", "tasks": [2]})
    (found,) = asked.open(shop)
    assert (found.title, found.tasks, found.state, found.kind) == ("now", [2], "open", "file")
    assert asked.about(found.id) == ABOUT and asked.count(shop) == 1 and asked.by_project() == {shop: 1}
    assert asked.asked(shop) == [{"key": "k", "title": "now", "tasks": [2], "waits": True}]


@pytest.mark.parametrize("allow", [True, False])
def test_an_answer_waits_for_the_team_and_what_it_was_about_goes(asked, shop, allow):
    asked.asks(shop, said())
    (found,) = asked.open(shop)
    done = asked.answer(found.id, allow=allow)
    assert done.state == ("allowed" if allow else "refused") and asked.about(found.id) == {}
    assert not asked.open(shop) and asked.answers(shop) == {"k": allow}
    assert asked.asks(shop, said()) is allow and not asked.open(shop)  # the team did not hear it yet
    with pytest.raises(QuestionClosedError) as refused:
        asked.answer(found.id, allow=not allow)
    assert refused.value.data["state"] == done.state
    asked.close(shop, "k", done.state)
    assert asked.answers(shop) == {} and asked.get(found.id).state == done.state
    asked.asks(shop, said())  # it came back
    assert [q.id > found.id for q in asked.open(shop)] == [True]


def test_what_is_no_longer_asked_is_withdrawn(asked, shop):
    asked.asks(shop, said("base:1", []))
    (found,) = asked.open()
    asked.close(shop, "base:1", "withdrawn")
    asked.close(shop, "never asked", "allowed")
    with pytest.raises(QuestionClosedError) as refused:
        asked.answer(found.id, allow=True)
    assert refused.value.data == {"state": "withdrawn", "by": ""} and asked.by_project() == {}


def test_over_http_it_is_read_and_answered_once(client, files_dir):
    services = build_services(client.app.state.db, files_dir)
    asked, shop = services.orbit_questions, services.projects.add("Shop", code="SHP").id
    asked.asks(shop, said())
    (listed,) = client.get("/api/orbit/questions", params={"project": shop}).json()
    assert (listed["project"], listed["tasks"], listed["kind"]) == (shop, [1], "file") and "shown" not in listed
    at = f"/api/orbit/questions/{listed['id']}"
    assert client.get(at).json()["shown"] == "+x"
    assert client.get("/api/questions/counts").json() == [{"project": shop, "waiting": 1}]
    assert client.get(f"/api/projects/{shop}/orbit").json()["asks"] == 1
    answered = client.post(f"{at}/answer", json={"allow": True}).json()  # with no manager to hear it
    assert (answered["state"], answered["shown"]) == ("allowed", "")
    again = client.post(f"{at}/answer", json={"allow": False})
    assert (again.status_code, again.json()["code"], again.json()["state"]) == (409, "orbit_question_closed", "allowed")
    assert client.get("/api/questions/counts").json() == [] and asked.answers(shop) == {"k": True}
    assert client.get("/api/orbit/questions/999").status_code == 404
