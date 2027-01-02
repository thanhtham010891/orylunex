"""HTTP routes of the Activity page and the activity feed."""

from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request
from starlette.responses import Response, StreamingResponse

from orylunex.actors.models import ActorKind
from orylunex.core.errors import BusyError
from orylunex.core.http import MAX_ID, MAX_PAGE_SIZE, Guard, ResponseModel, allow_query
from orylunex.core.live import Live, TooManyStreamsError
from orylunex.core.repository import utc_iso
from orylunex.history.repository import FeedKind
from orylunex.tasks.api import ProjectQuery, TaskEventOut, parse_project_filter
from orylunex.tasks.serializer import ActorRefOut
from orylunex.team.models import PresenceState
from orylunex.team.queries import TeamQueries
from orylunex.team.sessions import SessionKind, SessionStep, StepState


class TaskRefOut(ResponseModel):
    id: int
    title: str


class ActivityEventOut(TaskEventOut):
    """An event of a task, with the task it is about."""

    task: TaskRefOut


class MemberActorOut(ResponseModel):
    id: int
    name: str
    kind: ActorKind


class TeamMemberOut(ResponseModel):
    """An actor and its work. `working_on`: up to 3 of its tasks in progress, the latest changed first; `done_today`:
    its tasks done since the start of the org's day; `last_activity`: its newest event of a task, null if none."""

    actor: MemberActorOut
    working_on: list[TaskRefOut]
    in_progress: int
    unfinished: int
    done_today: int
    waiting_questions: int
    last_activity: ActivityEventOut | None


class PresenceOut(ResponseModel):
    """An agent's state on the Activity page: `working` (a runner has a session of it, or it called a tool within
    15 minutes), `waiting` (its runner asks), `not_seen`; `seen_at`, its last call of anything, and `seen_minutes`,
    how long ago by the server's clock (null: never); `has_work`, whether there is work for it in its active
    projects."""

    actor_id: int
    state: PresenceState
    seen_at: str | None
    seen_minutes: int | None
    has_work: bool


class SessionStepOut(ResponseModel):
    """A tool a session used, in a line: a command after `$ `, or what it did to which file. `at`: when it began, by the
    clock of the runner's machine."""

    at: str
    state: StepState
    text: str


class AgentSessionOut(ResponseModel):
    """A Claude Code session of an agent, as its runner tells: `running` (with `heard` false: nothing heard of it for
    3 minutes) or `stuck`, waiting for somebody. `task_id` is null for the PM's. `minutes`: since it began or, when
    stuck or not heard, since it was last heard of (`seen_at`). `doing`: its newest step, null before the first."""

    id: str
    actor_id: int
    project_id: int
    task_id: int | None
    step: SessionKind
    state: Literal["running", "stuck"]
    heard: bool
    minutes: int
    seen_at: str
    doing: SessionStepOut | None


class StuckOnOut(ResponseModel):
    id: int
    title: str


class StuckTaskOut(ResponseModel):
    """A task the agents can do no more on, until a person does something on it. `reason`: why, as the runner says it,
    null when it does not; `actor`: the agent that had it."""

    task: StuckOnOut
    project_id: int
    actor: ActorRefOut
    reason: str | None
    since: str


class LeftTaskOut(ResponseModel):
    id: int
    title: str
    version: int


class HeldOut(ResponseModel):
    """A milestone of which only tasks of people are left."""

    milestone: LeftTaskOut
    tasks: list[LeftTaskOut]


class LeftToPeopleOut(ResponseModel):
    """What the agents of a project leave alone. `pm`: its active project manager; without one, the rest is empty.
    `unseen`: the newest 200 of the `total` unfinished tasks that people made and nobody has, which the agents do not
    see. `held`: the milestones that wait for people only."""

    pm: ActorRefOut | None
    total: int
    unseen: list[LeftTaskOut]
    held: list[HeldOut]


class LatestOut(ResponseModel):
    """The id of the newest event (0: none yet)."""

    id: int


def _step_out(step: SessionStep) -> dict[str, Any]:
    return {"at": utc_iso(step.began), "state": step.state, "text": step.text}


def router(team: TeamQueries, guarded: Guard, live: Live, signed_in: Callable[[Request], bool]) -> APIRouter:
    """`signed_in`: whether the session of an open stream still holds."""
    api = APIRouter(prefix="/api")

    @api.get("/team", response_model=list[TeamMemberOut], dependencies=allow_query("project"))
    def team_members(project: ProjectQuery = None) -> list[dict[str, Any]]:
        """Every actor and its work, in one project or in Home ('none') if given: the people first, then the agents,
        the latest active first."""
        project_filter = parse_project_filter(project)
        return guarded(lambda: [m.to_dict() for m in team.members(project_filter)])

    @api.get("/team/left-to-people", response_model=LeftToPeopleOut, dependencies=allow_query("project", "task"))
    def left_to_people(
        project: Annotated[int, Query(ge=1, le=MAX_ID)],
        task: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only whether the PM does not see it")] = None,
    ) -> dict[str, Any]:
        """The tasks of a project that its agents leave to the people, to give them to its PM, and the milestones
        that wait for them."""

        def run() -> dict[str, Any]:
            left = team.left_to_people(project, task)
            return {
                "pm": left.pm and {"id": left.pm.id, "name": left.pm.name, "kind": left.pm.kind},
                "total": left.total,
                "unseen": left.unseen,
                "held": [{"milestone": m, "tasks": tasks} for m, tasks in left.held],
            }

        return guarded(run)

    @api.get("/team/presence", response_model=list[PresenceOut], dependencies=allow_query("project"))
    def presence(
        project: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only the agents of this project")] = None,
    ) -> list[dict[str, Any]]:
        """Every agent's state, for the Activity page to refresh apart from the activity."""
        return guarded(
            lambda: [
                {
                    "actor_id": p.actor_id,
                    "state": p.state,
                    "seen_at": utc_iso(p.seen_at) if p.seen_at else None,
                    "seen_minutes": p.seen_minutes,
                    "has_work": p.has_work,
                }
                for p in team.presence(project)
            ]
        )

    @api.get("/team/sessions", response_model=list[AgentSessionOut], dependencies=allow_query())
    def sessions() -> list[dict[str, Any]]:
        """What the sessions of the agents do now, for the cards of their tasks and the Activity page."""
        return guarded(
            lambda: [
                {
                    "id": s.id,
                    "actor_id": s.actor_id,
                    "project_id": s.project_id,
                    "task_id": s.task_id,
                    "step": s.step,
                    "state": s.state,
                    "heard": heard,
                    "minutes": minutes,
                    "seen_at": utc_iso(s.seen_at),
                    "doing": _step_out(s.doing) if s.doing else None,
                }
                for s, minutes, heard in team.shown_sessions()
            ]
        )

    @api.get("/team/stuck", response_model=list[StuckTaskOut], dependencies=allow_query("project"))
    def stuck(
        project: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only the tasks of this project")] = None,
    ) -> list[dict[str, Any]]:
        """The tasks the agents can do no more on, the longest waiting first. One leaves the list once a person did
        something on it, or the agents go on."""
        return guarded(
            lambda: [
                {
                    "task": {"id": t.id, "title": t.title},
                    "project_id": t.project_id,
                    "actor": {"id": t.actor_id, "name": t.actor_name, "kind": "agent"},
                    "reason": t.reason,
                    "since": utc_iso(t.since),
                }
                for t in team.sessions.stuck(project)
            ]
        )

    @api.get("/team/sessions/{session_id}/steps", response_model=list[SessionStepOut], dependencies=allow_query())
    def session_steps(session_id: Annotated[str, Path(max_length=36)]) -> list[dict[str, Any]]:
        """The last steps of a session that runs or is stuck, the newest last; none once it ended."""
        return guarded(lambda: [_step_out(s) for s in team.sessions.steps(session_id)])

    @api.get(
        "/activity",
        response_model=list[ActivityEventOut],
        dependencies=allow_query("limit", "before", "after", "actor", "project", "kind"),
    )
    def activity(
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
        before: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only the events older than this one")] = None,
        after: Annotated[int | None, Query(ge=0, le=MAX_ID, description="Only the events newer than this one")] = None,
        actor: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only those of this actor")] = None,
        project: ProjectQuery = None,
        kind: Annotated[
            FeedKind | None,
            Query(description="Only the comments, questions and answers; the changes of status; or of assignee"),
        ] = None,
    ) -> list[dict[str, Any]]:
        """The events of every task, newest first, each with its task. The next page is `before` the last id; what
        came since a page was loaded is `after` its first id (the newest `limit` of them)."""

        project_id: int | Literal["none"] | None = (
            "none" if project == "none" else None if project is None else int(project)
        )

        def run() -> list[dict[str, Any]]:
            found = team.activity(limit, before, actor, project_id, after=after, kind=kind)
            return [e.to_dict() | {"task": {"id": e.task_id, "title": title}} for e, title in found]

        return guarded(run)

    @api.get("/activity/latest", response_model=LatestOut, dependencies=allow_query())
    def latest_activity() -> dict[str, Any]:
        """The id of the newest event: an open page asks when `/api/changes` rings, and at an interval."""
        return guarded(lambda: {"id": team.latest()})

    # Outside the schema, which describes answers in JSON: this one is a stream that does not end.
    @api.get("/changes", include_in_schema=False, dependencies=allow_query())
    async def changes(request: Request) -> Response:
        """A stream of events that rings (`event: changed`) at once, then within a second or so of any write."""
        try:
            stream = live.open(lambda: signed_in(request))
        except TooManyStreamsError:
            raise BusyError("Too many pages are open", retry_after=60) from None
        # The last header: nginx passes each event on instead of filling a buffer first.
        headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        return StreamingResponse(stream, media_type="text/event-stream", headers=headers)

    return api
