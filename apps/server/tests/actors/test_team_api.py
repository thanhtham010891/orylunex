"""The team of a project as people see it, and what an admin changes there: its limits, and who leaves."""

import pytest

from orylunex.actors.roster import Wanted
from orylunex.core.errors import InvalidError
from orylunex.services import build_services


def new(name, about="Does the work", model="sonnet", specialty=None):
    return Wanted(None, name, specialty, about, model)


@pytest.fixture
def services(client, files_dir, clock):
    return build_services(client.app.state.db, files_dir, clock=clock)


@pytest.fixture
def web(services):
    return services.projects.add("Web", code="WEB")


@pytest.fixture
def lead(services, web):
    return services.actors.add_agent("lead", {web.id: "pm"}).actor


@pytest.fixture
def form(services, web, lead):
    return lambda *wanted: services.roster.set_team(web.id, wanted)


def test_the_team_as_people_see_it(client, services, web, lead, form, add_task):
    [ann] = form(new("ann", "Writes the API", specialty="backend")).team
    for assignee in (ann.id, ann.id, lead.id):
        add_task(client, "A task", project_id=web.id, assignee_id=assignee)
    done = add_task(client, "Old", project_id=web.id, assignee_id=ann.id)
    client.patch(f"/api/tasks/{done['id']}", json={"version": done["version"], "status": "done"})
    team = client.get(f"/api/projects/{web.id}/team").json()
    assert team["lead"] == {"id": lead.id, "name": "lead", "disabled": False}
    assert team["teammates"] == [
        {
            "id": ann.id,
            "name": "ann.web",
            "specialty": "backend",
            "about": "Writes the API",
            "model": "sonnet",
            "disabled": False,
            "unfinished": 2,
        }
    ]
    assert (team["max_teammates"], team["models"], team["made"], team["max_made"]) == (4, ["sonnet", "haiku"], 1, 30)
    assert client.get("/api/projects/99/team").status_code == 404


def test_an_admin_sets_the_limits_and_who_is_over_them_stays(client, services, web, form):
    form(new("ann"), new("bo"))
    url = f"/api/projects/{web.id}/team/limits"
    version = client.get(f"/api/projects/{web.id}").json()["version"]
    changed = client.put(url, json={"version": version, "max_teammates": 1, "models": ["haiku", "opus", "opus"]}).json()
    assert (changed["max_teammates"], changed["models"], len(changed["teammates"])) == (1, ["opus", "haiku"], 2)
    assert changed["version"] == version + 1 == client.get(f"/api/projects/{web.id}").json()["version"]
    stale = client.put(url, json={"version": version, "max_teammates": 3, "models": ["opus"]})
    assert (stale.status_code, stale.json()["code"]) == (409, "version_conflict")
    assert stale.json()["current"]["max_teammates"] == 1
    same = client.put(url, json={"version": version + 1, "max_teammates": 1, "models": ["opus", "haiku"]}).json()
    assert same["version"] == version + 1
    for wrong in ({"max_teammates": 0}, {"max_teammates": 21}, {"models": []}, {"models": ["gpt"]}):
        body = {"version": version + 1, "max_teammates": 1, "models": ["opus"], **wrong}
        assert client.put(url, json=body).status_code == 422
    with pytest.raises(InvalidError, match="1 teammates at once"):
        form(new("cy"), new("di"))


def test_an_admin_dismisses_a_teammate(client, services, web, lead, form, add_task):
    ann, bo = form(new("ann"), new("bo")).team
    task = add_task(client, "Hers", project_id=web.id, assignee_id=ann.id)
    assert client.delete(f"/api/projects/{web.id}/team/{ann.id}").status_code == 204
    now = client.get(f"/api/tasks/{task['id']}").json()
    assert now["assignee"]["id"] == lead.id
    [event] = [e for e in client.get(f"/api/tasks/{task['id']}/history").json() if e["type"] == "updated"]
    assert event["actor"]["kind"] == "human"
    assert [t["id"] for t in client.get(f"/api/projects/{web.id}/team").json()["teammates"]] == [bo.id]
    for other in (ann.id, lead.id, 999):  # no longer there, not a teammate, nobody
        assert client.delete(f"/api/projects/{web.id}/team/{other}").status_code == 404


def test_the_agents_say_which_a_pm_made(client, web, lead, form):
    form(new("ann"))
    made = {a["name"]: a["made_by_project"] for a in client.get("/api/agents").json()}
    assert made == {"lead": None, "ann.web": web.id}
