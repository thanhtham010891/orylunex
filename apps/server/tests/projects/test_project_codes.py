"""The code of a project: how agents name it."""

import pytest

from orylunex.core.errors import DuplicateNameError
from orylunex.projects.models import code_from_name
from orylunex.projects.service import DuplicateCodeError, ProjectNotFoundError


def free(*taken):
    return lambda code: code in taken


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Website", "WEBSITE"),
        ("Đường sắt Bắc Nam", "DUONGSATBA"),
        ("Ứng dụng di động", "UNGDUNGDID"),
        ("2027", "P2027"),
        ("1", "P1"),
        ("A", "AX"),
        ("!!!", "PX"),
        ("Hiring a product designer", "HIRINGAPRO"),
    ],
)
def test_a_code_is_made_from_the_name(name, code):
    made = code_from_name(name, free())
    assert made == code
    assert 2 <= len(made) <= 10


def test_a_taken_code_gets_a_number():
    assert code_from_name("Web", free("WEB")) == "WEB-2"
    assert code_from_name("Web", free("WEB", "WEB-2")) == "WEB-3"
    taken = {"WEBSITEABC"} | {f"WEBSITEA-{n}" for n in range(2, 10)}
    assert code_from_name("Website ABC", lambda c: c in taken) == "WEBSITE-10"


def test_a_project_left_without_a_code_gets_one_and_a_given_code_is_kept_in_upper_case(project_service):
    assert project_service.add("Website").code == "WEBSITE"
    assert project_service.add("Website 2", code="web-2").code == "WEB-2"
    assert project_service.add("Còn lại").code == "CONLAI"


@pytest.mark.parametrize("code", ["W", "2WEB", "WEB SITE", "WEBSITE-ABC", "web_2", "Đ1", ""])
def test_a_code_of_the_wrong_form_is_refused(project_service, code):
    with pytest.raises(ValueError, match="A project's code is 2 to 10 letters"):
        project_service.add("Web", code=code)


def test_a_code_is_unique_in_any_case(project_service):
    first = project_service.add("Web", code="WEB")
    with pytest.raises(DuplicateCodeError, match="already the code"):
        project_service.add("Other", code="web")
    other = project_service.add("Other", code="OTH")
    with pytest.raises(DuplicateCodeError):
        project_service.update(other.id, code="Web")
    assert project_service.update(first.id, code="web").code == "WEB"  # its own code, in another case


def test_a_project_is_found_by_its_code_in_any_case(project_service):
    project = project_service.add("Web", code="WEB")
    assert project_service.by_code("web").id == project.id
    project_service.update(project.id, code="SITE")
    assert project_service.by_code("Site").id == project.id
    with pytest.raises(ProjectNotFoundError, match="Project WEB not found"):
        project_service.by_code("web")


def test_the_api_sets_and_changes_a_code(client):
    made = client.post("/api/projects", json={"name": "Website"})
    assert (made.status_code, made.json()["code"]) == (201, "WEBSITE")
    given = client.post("/api/projects", json={"name": "Mobile", "code": "app"}).json()
    assert given["code"] == "APP"
    taken = client.post("/api/projects", json={"name": "Other", "code": "App"})
    assert (taken.status_code, taken.json()["code"], taken.json()["field"]) == (409, "duplicate_name", "code")
    assert "field" not in client.post("/api/projects", json={"name": "website", "code": "W2"}).json()
    changed = client.patch(f"/api/projects/{given['id']}", json={"code": "MOB", "version": given["version"]})
    assert (changed.status_code, changed.json()["code"]) == (200, "MOB")
    wrong = client.patch(f"/api/projects/{given['id']}", json={"code": None, "version": changed.json()["version"]})
    assert wrong.status_code == 422


def test_the_unique_indexes_refuse_what_two_requests_at_once_got_past_the_checks_with(project_service, monkeypatch):
    """The checks find nothing (another request added the project meanwhile): the index refuses it, as they would."""
    project_service.add("Web", code="WEB")
    other = project_service.add("Api", code="API")
    monkeypatch.setattr(type(project_service._projects), "find_by_code", lambda *_a, **_k: None)
    monkeypatch.setattr(type(project_service._projects), "find_by_name", lambda *_a, **_k: None)
    with pytest.raises(DuplicateCodeError) as code_taken:
        project_service.add("Site", code="web")
    assert code_taken.value.data == {"field": "code"}
    with pytest.raises(DuplicateNameError) as name_taken:
        project_service.add("web", code="SITE")
    assert not isinstance(name_taken.value, DuplicateCodeError)
    with pytest.raises(DuplicateCodeError):
        project_service.update(other.id, code="WEB")
    with pytest.raises(DuplicateNameError):
        project_service.update(other.id, name="WEB")
