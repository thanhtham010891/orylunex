"""What a runner asks (assistant/agent_routes.py): what a PM and its team can work on now, and what people
wrote to a session at work; and what it says of its sessions, for people. Internal tools: they pass the checks of every
call, and no agent sees or calls them. Ids, counts, the names of statuses and agents only, but for the notes."""

import hashlib
import json
from typing import Annotated, Any

from pydantic import Field, model_validator

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ActorRef, ProjectCode, TaskRef
from orylunex.assistant.errors import not_found
from orylunex.assistant.reads import brief_hash
from orylunex.assistant.toolbox import Tool
from orylunex.core.errors import InvalidError
from orylunex.core.http import MAX_ID, StrictBody
from orylunex.tasks.models import TaskStatus
from orylunex.team.ready import OpenTask
from orylunex.team.sessions import (
    MAX_AT,
    MAX_STEP_TEXT,
    MAX_STEPS,
    SessionKind,
    SessionNote,
    SessionRepository,
    SessionState,
    SessionStep,
    StepState,
)


class ReadyInput(StrictBody):
    project: ProjectCode


class NotesInput(StrictBody):
    task: TaskRef
    after: Annotated[int, Field(ge=0, le=MAX_ID)]


class StepInput(StrictBody):
    """One tool a session used, in a line for people. `at`: seconds since 1970, by the runner's clock."""

    at: Annotated[int, Field(ge=0, le=MAX_AT)]
    state: StepState
    text: Annotated[str, Field(min_length=1, max_length=MAX_STEP_TEXT)]


class SessionInput(StrictBody):
    """What a runner says of a session (PUT /agent/sessions/{id})."""

    id: Annotated[str, Field(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
    project: ProjectCode
    actor: ActorRef  # whose session: the PM itself, or a teammate
    task: TaskRef | None = None
    step: SessionKind
    state: SessionState
    steps: Annotated[list[StepInput], Field(max_length=MAX_STEPS)] | None = None  # None: as they were

    @model_validator(mode="after")
    def _one(self) -> "SessionInput":
        if (self.step == "work") != (self.task is not None):
            raise InvalidError("step work has a task, any other none")
        return self


MAX_NOTES = 20


def digest(answer: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(answer, sort_keys=True).encode()).hexdigest()[:12]


class Ready:
    def __init__(self, access: Access):
        self._a = access

    def ready(self, data: ReadyInput) -> dict[str, Any]:
        view, membership = self._a.view, self._a.membership
        project_id = self._a.resolved.project(data.project)
        if not membership.is_pm(project_id):
            raise not_found("Project", data.project)
        loose, left_out = view.ready.loose(project_id)
        answer: dict[str, Any] = {
            "actor": membership.agent.id,
            "name": membership.agent.name,
            "paused": project_id in membership.paused,
            "statuses": [s.name for s in view.statuses_of([project_id]) if s.category == TaskStatus.IN_PROGRESS],
            "milestones": [
                {"id": m.id, "tasks": m.tasks, "open": [_open(t) for t in m.open]}
                for m in view.ready.milestones(project_id)
            ],
            "finished": view.ready.finished(project_id),
            "loose": [_open(t) for t in loose],
            "loose_left_out": left_out,
        }
        waits = self._waits_to_end(project_id)
        answer["pm"] = self._pm(project_id, waits)
        answer["team"] = self._team(project_id, waits)
        # Not in the digest: each change the agent itself makes would move it.
        return {"cursor": digest(answer), **answer, "changes_left": self._a.changes_left(project_id)}

    def _waits_to_end(self, project_id: int) -> set[int]:
        """Only tasks that are active there now: a proposal can wait for one that is gone since."""
        asked = self._a.view.waits_to_end(project_id)
        return {i for i, where in self._a.view.lookup.active_tasks(asked).items() if where == project_id}

    def _tasks(self, actor_id: int, project_id: int) -> list[dict[str, Any]]:
        return [
            {
                "id": t.id,
                "status_name": t.status_name,
                "priority": t.priority,
                "milestone": t.milestone,
                "turn": t.turn,
            }
            for t in self._a.view.ready.tasks(actor_id, project_id)
        ]

    def _team(self, project_id: int, waits: set[int]) -> dict[str, Any]:
        """For the whole team. `decided`: the number of the last decision on a proposal of
        the PM; `waits_person`: how many proposals wait for a person; `waits_to_end`: the tasks whose end was proposed;
        `unreported`: those whose code is not known yet."""
        view = self._a.view
        return {
            "decided": view.last_decided(project_id),
            "waits_person": view.waits_person(project_id),
            "waits_to_end": sorted(waits),
            "unreported": view.unreported(project_id),
            "merges": [
                {"proposal": m.proposal, "task": m.task, "commit": m.commit, "milestone": m.milestone}
                for m in view.mergeable(project_id)
            ],
            "teammates": [
                {
                    "id": a.id,
                    "agent": a.public_id,
                    "name": a.name,
                    "model": a.models.get(project_id),
                    "tasks": self._tasks(a.id, project_id),
                }
                for a in view.teammates(project_id)
            ],
        }

    def _pm(self, project_id: int, waits: set[int]) -> dict[str, Any]:
        """What there is for the PM. A task whose end it proposed does not start it again: somebody else is asked. Nor
        does one whose code is not known yet: the PM cannot finish it before."""
        view, me = self._a.view, self._a.membership.agent.id
        here = view.rights.as_agent().within(frozenset({project_id}))  # what it may act on, not all there is
        turn, activity = view.ready.pm_events(me, project_id, view.rights.named)
        handover = [m for m in view.ready.handover(me, project_id) if m not in waits]
        later = waits | set(view.unreported(project_id))
        not_now = sum(t.id in later for t in view.ready.tasks(me, project_id)) if later else 0
        held = view.actionable(here) - not_now + view.questions_waiting_for_me(here) + view.ready.unassigned(project_id)
        return {
            "turn": turn,
            "activity": activity,
            "brief": brief_hash(view.project(project_id).description),
            "handover": handover,
            "held": held + len(handover),
        }

    def notes(self, data: NotesInput) -> dict[str, Any]:
        """What the session of a teammate at work on a task should read now, asked by the PM's runner."""
        view, membership = self._a.view, self._a.membership
        task = view.task(data.task)
        if not membership.is_pm(task.project_id) or task.assignee_id in (None, membership.agent.id):
            raise not_found("Task", data.task)
        found = view.ready.notes(task.assignee_id or 0, data.task, data.after, MAX_NOTES)
        return {
            "notes": [
                {"event": n.event, "who": n.who or "a person", "by_a_person": n.by_a_person, "text": n.text}
                for n in found
            ]
        }

    def session(self, data: SessionInput) -> dict[str, Any]:
        """Notes that a session of the team runs: after the answer and best-effort, as presence."""
        note, now = self._note(data), self._a.view.now()
        self._a.later(lambda conn: SessionRepository.note(conn, note, now))
        return {"saved": True}

    def session_over(self, data: SessionInput) -> dict[str, Any]:
        """Keeps how a session ended, or that it needs a person: refused when Orylunex is busy, and then said again."""
        self._a.records.session(self._note(data))
        return {"saved": True}

    def _note(self, data: SessionInput) -> SessionNote:
        """What is said of a session with its PM's token: no change of an agent. An id that is another agent's, or a
        task of another project, is not found."""
        view, me = self._a.view, self._a.membership.agent.id
        project_id = self._a.resolved.project(data.project)
        if not self._a.membership.is_pm(project_id):
            raise not_found("Project", data.project)
        whose = {me} if data.step == "lead" else {a.id for a in view.teammates(project_id)}
        if data.step == "work" and data.state != "running":
            whose.add(me)  # a task that is stuck may have been given to the PM, who never works on one
        if data.actor not in whose:
            raise not_found("Actor", data.actor)
        if view.sessions.owner(data.id) not in (None, data.actor):
            raise not_found("Session", data.id)
        if data.task is not None and view.task(data.task).project_id != project_id:
            raise not_found("Task", data.task)
        steps = None if data.steps is None else [SessionStep(s.at, s.state, s.text) for s in data.steps]
        return SessionNote(data.id, data.actor, project_id, data.task, data.step, data.state, steps)

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool("notes", "What people wrote to a session.", NotesInput, self.notes, internal=True),
            Tool("session", "What a session is doing.", SessionInput, self.session, internal=True),
            Tool(
                "session_over",
                "How a session ended.",
                SessionInput,
                self.session_over,
                internal=True,
                records=True,
            ),
            Tool("ready", "What a runner may start now.", ReadyInput, self.ready, internal=True),
        ]


def _open(task: OpenTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "status_name": task.status_name,
        "assignee": task.assignee_id,
        "waits": task.waits,
        "person": task.person,
        "persons": task.persons,
    }
