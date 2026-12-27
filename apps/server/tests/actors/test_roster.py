"""The team a project's PM forms: made, changed and dismissed as one list, within the limits of the project."""

import pytest
from teammates import add_teammate

from orylunex.actors import service as actor_service
from orylunex.actors.models import MODELS, ActorKind
from orylunex.actors.roster import MAX_MADE, Wanted
from orylunex.core.errors import InvalidError, NotFoundError
from orylunex.runner import orbitfile


def new(name, about="Does the work", model="sonnet", specialty=None):
    return Wanted(None, name, specialty, about, model)


def stays(teammate, **changes):
    now = {"specialty": teammate.specialty, "about": teammate.about, "model": teammate.model, **changes}
    return Wanted(teammate.id, None, **now)


@pytest.fixture
def web(services):
    return services.projects.add("Web", code="WEB")


@pytest.fixture
def lead(services, web):
    return services.actors.add_agent("lead", {web.id: "pm"}).actor


@pytest.fixture
def form(services, web, lead):
    return lambda *wanted: services.roster.set_team(web.id, wanted)


def allow(db, project, **limits):
    for column, value in limits.items():
        db.query(f"UPDATE projects SET {column} = ? WHERE id = ?", (value, project.id))


def test_the_models_are_those_the_runner_knows():
    assert MODELS == orbitfile.MODELS


def test_a_new_teammate_is_an_agent_of_the_project_without_a_token(db, services, web, form):
    change = form(new("ann", "Writes the API", specialty="backend"), new("Bo", model="haiku"))
    assert [(t.name, t.specialty, t.about, t.model) for t in change.team] == [
        ("ann.web", "backend", "Writes the API", "sonnet"),
        ("Bo.web", None, "Does the work", "haiku"),
    ]
    assert (change.made, change.changed, change.dismissed) == ({t.id for t in change.team}, set(), [])
    ann = services.actors.get(change.team[0].id)
    assert (ann.kind, ann.projects, ann.made_by_project) == (ActorKind.AGENT, {web.id: "teammate"}, web.id)
    assert (ann.abouts, ann.models) == ({web.id: "Writes the API"}, {web.id: "sonnet"})
    assert db.query("SELECT token_hash FROM actors WHERE id = ?", (ann.id,))[0]["token_hash"] is None


def test_the_same_list_again_changes_nothing_and_another_one_what_differs(services, form):
    ann, bo = form(new("ann"), new("bo")).team
    versions = [services.actors.get(t.id).version for t in (ann, bo)]
    again = form(stays(ann), stays(bo))
    assert (again.made, again.changed, again.dismissed) == (set(), set(), [])
    assert [services.actors.get(t.id).version for t in (ann, bo)] == versions
    change = form(stays(ann, about="Reviews"), stays(bo), new("cy"))
    assert (change.changed, [t.about for t in change.team]) == ({ann.id}, ["Reviews", "Does the work", "Does the work"])
    assert services.actors.get(ann.id).version == versions[0] + 1


def test_a_name_taken_anywhere_gets_a_number_and_no_refusal(services, form):
    services.actors.add_agent("ANN.web")
    assert [t.name for t in form(new("ann")).team] == ["ann.web-2"]


def test_the_name_of_a_dismissed_teammate_kept_for_its_history_gets_a_number(services, web, form):
    [ann] = form(new("ann")).team
    services.tasks.add("T", project_id=web.id, assignee_id=ann.id)
    form()
    assert [t.name for t in form(new("ann")).team] == ["ann.web-2"]


def test_dismissing_gives_the_unfinished_tasks_to_the_pm(services, web, lead, form):
    [ann] = form(new("ann")).team
    open_task = services.tasks.add("Open", project_id=web.id, assignee_id=ann.id)
    done = services.tasks.add("Done", project_id=web.id, assignee_id=ann.id)
    services.tasks.complete(done.id)
    assert form().dismissed == [("ann.web", 1)]
    assert services.tasks.get(open_task.id).assignee_id == lead.id
    assert services.tasks.get(done.id).assignee_id == ann.id
    kept = services.actors.get(ann.id)
    assert (kept.name, kept.projects) == ("ann.web", {})


def test_a_disabled_pm_is_given_no_task(services, web, lead, form):
    """Nobody works on what a disabled agent has; without an assignee, it is seen to need one."""
    [ann, bo] = form(new("ann"), new("bo")).team
    of_ann, of_bo = (services.tasks.add("T", project_id=web.id, assignee_id=a.id) for a in (ann, bo))
    services.actors.set_disabled(lead.public_id, True)
    services.roster.dismiss(web.id, ann.id)
    services.actors.set_access(services.actors.get(bo.id).public_id, projects={})
    assert [services.tasks.get(t.id).assignee_id for t in (of_ann, of_bo)] == [None, None]


def test_a_list_refused_leaves_the_tasks_and_the_team_as_they_were(services, web, form, monkeypatch):
    """The org is full: the refusal comes after the dismissal, which is undone with it."""
    [ann] = form(new("ann")).team
    task = services.tasks.add("Open", project_id=web.id, assignee_id=ann.id)
    monkeypatch.setattr("orylunex.actors.roster.MAX_ACTORS", 3)
    with pytest.raises(InvalidError) as refused:
        form(new("bo"))
    assert str(refused.value) == "No teammate can be added now"  # no number: it would tell of other projects
    assert services.tasks.get(task.id).assignee_id == ann.id
    assert services.actors.get(ann.id).projects == {web.id: "teammate"}


def test_a_teammate_that_left_no_trace_is_removed(services, form):
    [ann] = form(new("ann")).team
    assert form().dismissed == [("ann.web", 0)]
    assert ann.id not in [a.id for a in services.actors.list()]


def test_a_teammate_a_comment_mentions_keeps_its_name(services, web, form):
    [ann] = form(new("ann")).team
    task = services.tasks.add("T", project_id=web.id)
    services.comments.add(task.id, f"@{ann.id} look")
    form()
    assert services.actors.get(ann.id).name == "ann.web"


def test_an_agent_a_person_made_is_never_removed(db, services, web, form):
    """Not by the PM: it leaves the team and stays in the organization."""
    made = add_teammate(db, services, "hand-made", web.id)
    assert form().dismissed == [("hand-made", 0)]
    assert services.actors.get(made.id).projects == {}


def test_agents_that_are_not_teammates_are_left_alone(services, web, lead, form):
    dev = services.actors.add_agent("dev").actor
    form(new("ann"))
    form()
    assert services.actors.get(dev.id).projects == {}
    assert services.actors.get(lead.id).projects == {web.id: "pm"}
    for other in (dev, lead):
        with pytest.raises(InvalidError, match=f"Actor {other.id} is not a teammate of WEB"):
            form(Wanted(other.id, None, None, "x", "sonnet"))


def test_a_project_has_as_many_teammates_at_once_as_an_admin_allows(db, web, form):
    form(*[new(f"m{n}") for n in range(4)])
    with pytest.raises(InvalidError, match="WEB may have 4 teammates at once"):
        form(*[new(f"m{n}") for n in range(5)])
    allow(db, web, max_teammates=5)
    assert len(form(*[new(f"n{n}") for n in range(5)]).team) == 5


def test_the_31st_teammate_ever_made_is_refused(db, web, form):
    allow(db, web, teammates_made=MAX_MADE - 1)
    [last] = form(new("last")).team
    with pytest.raises(InvalidError, match="30 teammates at most are ever made in WEB"):
        form(new("more"))
    assert [t.id for t in form(stays(last, about="Goes on")).team] == [last.id]


def test_one_dismissed_without_a_trace_no_longer_counts(services, web, form):
    [ann, bo] = form(new("ann"), new("bo")).team
    services.tasks.add("T", project_id=web.id, assignee_id=bo.id)
    form()
    assert (services.actors.get(ann.id), services.roster.team(web.id).limits.made) == (None, 1)


def test_one_an_admin_disabled_takes_no_place_and_is_not_the_pm_s(db, services, web, form):
    allow(db, web, max_teammates=1)
    [ann] = form(new("ann")).team
    services.tasks.add("T", project_id=web.id, assignee_id=ann.id)
    services.actors.set_disabled(services.actors.get(ann.id).public_id, True)
    change = form(new("bo"))
    assert ([t.name for t in change.team], change.dismissed) == (["bo.web"], [])
    assert [(t.name, t.disabled) for t in services.roster.team(web.id).teammates] == [
        ("ann.web", True),
        ("bo.web", False),
    ]
    with pytest.raises(InvalidError, match="is not a teammate of WEB"):
        form(stays(ann))


@pytest.mark.parametrize("pm_stays", [True, False])
def test_what_an_agent_taken_out_by_an_admin_had_left_goes_to_the_pm_or_nobody(db, services, web, lead, pm_stays):
    old = add_teammate(db, services, "dev", web.id)
    task = services.tasks.add("T", project_id=web.id, assignee_id=old.id)
    done = services.tasks.complete(services.tasks.add("Old", project_id=web.id, assignee_id=old.id).id)
    if not pm_stays:
        services.actors.set_access(lead.public_id, projects={})
    services.actors.set_access(old.public_id, projects={})
    assert services.tasks.get(task.id).assignee_id == (lead.id if pm_stays else None)
    assert services.tasks.get(done.id).assignee_id == old.id


def test_only_the_models_of_the_project_are_given(db, web, form):
    with pytest.raises(InvalidError, match="ann: the models allowed in WEB are sonnet, haiku"):
        form(new("ann", model="opus"))
    allow(db, web, team_models='["opus"]')
    assert form(new("ann", model="opus")).team[0].model == "opus"


@pytest.mark.parametrize("name", ["", "none", "None", "a b", "a.b", "1st", "@ann", "x" * 25, "ann\n--"])
def test_a_name_that_could_not_be_mentioned_is_refused(form, name):
    with pytest.raises(InvalidError, match="A teammate's name is"):
        form(new(name))


def test_the_longest_name_fits_with_its_code_and_number(services, web, form):
    services.actors.add_agent("x" * 24 + ".web")
    [made] = form(new("x" * 24)).team
    assert made.name == "x" * 24 + ".web-2"
    assert actor_service.clean_name(made.name) == made.name


def test_a_teammate_given_twice_is_refused(form):
    with pytest.raises(InvalidError, match="ANN is in the team already, or given twice"):
        form(new("ann"), new("ANN"))
    [ann] = form(new("ann")).team
    with pytest.raises(InvalidError, match="ann is in the team already, or given twice"):
        form(stays(ann), new("ann"))
    with pytest.raises(InvalidError, match=f"Actor {ann.id} is given twice"):
        form(stays(ann), stays(ann))
    with pytest.raises(InvalidError, match="Give the id"):
        form(Wanted(ann.id, "ann", None, "x", "sonnet"))


def test_an_unknown_project_is_not_found(services):
    with pytest.raises(NotFoundError):
        services.roster.set_team(99, [])


# ---------------- what an admin may still do ----------------


def test_nobody_gets_a_token_for_a_teammate_its_pm_made(services, form):
    [ann] = form(new("ann")).team
    actor = services.actors.get(ann.id)
    with pytest.raises(InvalidError, match=r"ann\.web was made by the PM of its project"):
        services.actors.new_token(actor.public_id)
    lead = services.actors.list()[1]
    with pytest.raises(InvalidError, match="no token of its own"):
        services.actors.new_tokens([(lead.public_id, lead.version), (actor.public_id, actor.version)])


def test_an_admin_makes_no_teammate_and_no_deputy(services, web, lead):
    with pytest.raises(InvalidError, match="Only the PM of a project makes its teammates"):
        services.actors.add_agent("x", {web.id: "teammate"})
    with pytest.raises(InvalidError, match="Only the PM"):
        services.actors.set_access(lead.public_id, projects={web.id: "teammate"})
    with pytest.raises(InvalidError, match="No project can have a deputy"):
        services.actors.add_agent("x", {web.id: "deputy"})


def test_an_admin_takes_a_teammate_out_and_gives_it_nothing_else(services, web, form):
    other = services.projects.add("Other", code="OT")
    [ann] = form(new("ann", specialty="api")).team
    public_id = services.actors.get(ann.id).public_id
    for access in ({other.id: "pm"}, {web.id: "teammate", other.id: "pm"}):
        with pytest.raises(InvalidError, match="it can only be taken out of it"):
            services.actors.set_access(public_id, projects=access)
    with pytest.raises(InvalidError, match="Only the PM"):
        services.actors.set_access(public_id, projects={other.id: "teammate"})
    after = services.actors.set_access(public_id, projects={web.id: "teammate"})
    assert (after.specialties, after.abouts, after.models) == (
        {web.id: "api"},
        {web.id: "Does the work"},
        {web.id: "sonnet"},
    )
    assert services.actors.set_access(public_id, projects={}).projects == {}


def test_a_teammate_outlives_its_project_without_a_role(services, web, form):
    [ann] = form(new("ann")).team
    services.projects.delete(web.id)
    left = services.actors.get(ann.id)
    assert left.projects == {}
