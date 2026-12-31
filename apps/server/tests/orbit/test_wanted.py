"""Whether a project's orbit is wanted on, what that holds back, and the token it asks with."""

import json

import pytest

from orylunex.actors.callers import ORBIT_PREFIX, SESSION_PREFIX
from orylunex.actors.service import NotAllowedError
from orylunex.orbit.service import NotReadyError, OrbitOnError, WrongConfigurationError

TEXT = 'repository = "/work/shop"\nbase_branch = "main"\n'


@pytest.fixture
def shop(services):
    """A project with its PM and a configuration, ready to start."""
    project = services.projects.add("Shop", code="SHP")
    pm = services.actors.add_agent("lead-1", {project.id: "pm"})
    services.orbit.configure(project.id, TEXT, 0, [])
    return project, pm


def events(services, project):
    return [(e.type, e.changes) for e in services.projects.history(project.id)[0]]


def test_start_needs_a_pm_and_a_configuration(services):
    project = services.projects.add("Shop", code="SHP")
    with pytest.raises(NotReadyError) as said:
        services.orbit.start(project.id, [])
    assert said.value.data == {"missing": "configuration"} and services.orbit.orbit(project.id) is None
    services.orbit.configure(project.id, TEXT, 0, [])
    with pytest.raises(NotReadyError) as said:
        services.orbit.start(project.id, [])
    assert said.value.data == {"missing": "pm"}


def test_the_second_start_changes_nothing_and_a_new_text_waits_for_the_next(services, shop):
    project, _ = shop
    first = services.orbit.start(project.id, [])
    assert first.wanted and (first.text, first.text_version) == (TEXT, 1) and len(first.copy) == 16
    services.orbit.configure(project.id, TEXT + 'check = "npm test"\n', 1, [])
    assert services.orbit.start(project.id, []) == first
    off = services.orbit.stop(project.id)
    assert not off.wanted and services.orbit.stop(project.id) == off
    again = services.orbit.start(project.id, [])
    assert (again.text_version, again.copy) == (2, first.copy)
    seen = [t.removeprefix("orbit_") for t, _ in events(services, project)]
    assert seen == ["started", "stopped", "configured", "started", "configured"]


def test_a_text_that_is_not_right_any_more_is_not_started(services, shop):
    project, _ = shop
    services.orbit.configure(project.id, TEXT + 'allow_read = ["/work/data"]\n', 1, [])
    with pytest.raises(WrongConfigurationError):
        services.orbit.start(project.id, ["/work/data"])
    assert services.orbit.orbit(project.id) is None


def test_why_it_stopped_by_itself_is_kept_until_the_next_start(services, shop):
    project, _ = shop
    services.orbit.start(project.id, [])
    services.orbit.stopped_by_itself(project.id, "branches", {"branches": {"orylunex/m-1": "abc"}})
    services.orbit.stopped_by_itself(project.id, "unknown", {})  # said once
    found = services.orbit.orbit(project.id)
    assert (found.wanted, found.reason, found.about) == (False, "branches", {"branches": {"orylunex/m-1": "abc"}})
    assert events(services, project)[0] == ("orbit_stopped", {"reason": "branches"})
    assert services.orbit.start(project.id, []).reason == ""


def test_a_force_stop_is_noted_also_when_it_was_stopping(services, shop):
    project, _ = shop
    services.orbit.start(project.id, [])
    services.orbit.stop(project.id)
    services.orbit.stop(project.id, force=True)
    assert [t for t, _ in events(services, project)][:2] == ["orbit_force_stopped", "orbit_stopped"]


def test_while_it_is_on_its_project_keeps_its_code_and_its_pm(services, shop):
    project, pm = shop
    ident = pm.actor.public_id
    services.orbit.start(project.id, [])
    refused = (
        lambda: services.projects.delete(project.id),
        lambda: services.projects.update(project.id, code="NEW"),
        lambda: services.actors.set_access(ident, projects={}),
        lambda: services.actors.set_disabled(ident, True),
        lambda: services.actors.remove(ident),
    )
    for change in refused:
        with pytest.raises(OrbitOnError):
            change()
    services.projects.update(project.id, name="Shop 2")
    other = services.projects.add("Other", code="OT")
    services.actors.set_access(ident, projects={project.id: "pm", other.id: "pm"})
    services.orbit.stop(project.id)
    services.projects.update(project.id, code="NEW")
    services.projects.delete(project.id)
    assert services.orbit.orbits() == []


# ---------------- its token ----------------


def test_the_token_of_an_orbit_is_the_pm_s_in_one_project_beside_its_own(services, shop):
    project, pm = shop
    ident, calls = pm.actor.public_id, services.callers
    other = services.projects.add("Other", code="OT")
    services.actors.set_access(ident, projects={project.id: "pm", other.id: "pm"})
    first = calls.begin_orbit(pm.actor.id, project.id)
    caller = calls.authenticate(ident, first)
    assert first.startswith(ORBIT_PREFIX) and [p for p, _, _ in calls.memberships(caller)] == [project.id]
    assert calls.authenticate(ident, pm.token).orbit is None  # goes on
    services.actors.new_token(ident)
    assert calls.authenticate(ident, first).orbit == caller.orbit  # a new one of the agent ends nothing here
    second = calls.begin_orbit(pm.actor.id, project.id)
    for wrong in (first, second + "x", ORBIT_PREFIX):
        with pytest.raises(NotAllowedError):
            calls.authenticate(ident, wrong)
    with pytest.raises(NotAllowedError):
        calls.authenticate("act_00000000", second)
    services.actors.set_access(ident, projects={other.id: "pm"})
    with pytest.raises(NotAllowedError):
        calls.authenticate(ident, second)


def test_the_sessions_of_an_orbit_end_with_it(services, shop):
    project, pm = shop
    ident, calls = pm.actor.public_id, services.callers
    orbit = calls.authenticate(ident, calls.begin_orbit(pm.actor.id, project.id)).orbit
    _, its = calls.open(pm.actor.id, pm.actor.id, project.id, "lead", None, orbit.id)
    assert its.startswith(SESSION_PREFIX) and calls.authenticate(ident, its).session
    calls.end_orbit(project.id)
    with pytest.raises(NotAllowedError):
        calls.authenticate(ident, its)
    _, own = calls.open(pm.actor.id, pm.actor.id, project.id, "lead", None)
    calls.begin_orbit(pm.actor.id, project.id)
    assert calls.end_orbits() == 1 and calls.authenticate(ident, own).session


def test_nothing_secret_is_kept(services, shop, db):
    project, pm = shop
    token = services.callers.begin_orbit(pm.actor.id, project.id)
    kept = [tuple(r) for r in db.query("SELECT * FROM orbit_tokens")]
    assert token not in json.dumps(kept)


def test_a_force_stop_where_no_orbit_ever_was_leaves_no_trace(services, shop):
    project, _ = shop
    assert services.orbit.stop(project.id, force=True) is None
    assert [t for t, _ in events(services, project) if t.startswith("orbit_")] == ["orbit_configured"]
