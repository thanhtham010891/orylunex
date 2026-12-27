"""What a runner that opens one session per task asks (assistant/agent_routes.py): what the agent can work on now, and
the text a session starts with. Internal tools: they pass the checks of every call, and no agent sees or calls them.
Ids, counts and the names of statuses only: no title, text or name of a person."""

import hashlib
import json
from typing import Annotated, Any

from pydantic import Field, model_validator

from orylunex.actors.models import Role
from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ProjectCode, TaskRef
from orylunex.assistant.errors import not_found
from orylunex.assistant.reads import brief_hash
from orylunex.assistant.session_texts import STEPS, Step, session_text
from orylunex.assistant.toolbox import Tool
from orylunex.core.errors import InvalidError
from orylunex.core.http import MAX_ID, StrictBody
from orylunex.tasks.models import ProjectsIn, TaskStatus
from orylunex.team.sessions import (
    MAX_AT,
    MAX_STEP_TEXT,
    MAX_STEPS,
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
    task: TaskRef | None = None
    step: Step
    state: SessionState
    steps: Annotated[list[StepInput], Field(max_length=MAX_STEPS)] | None = None  # None: as they were

    @model_validator(mode="after")
    def _one(self) -> "SessionInput":
        if (self.step == "plan") != (self.task is None):
            raise InvalidError("step plan has no task, any other step one")
        return self


class SessionTextInput(StrictBody):
    step: Annotated[Step, Field(description=f"One of: {', '.join(STEPS)}")]
    task: TaskRef | None = None
    project: ProjectCode | None = None

    @model_validator(mode="after")
    def _one(self) -> "SessionTextInput":
        if (self.step == "plan") != (self.task is None) or (self.task is None) == (self.project is None):
            raise InvalidError("step plan takes a project, any other step a task")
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
        self._works_in(project_id, data.project)
        loose, left_out = view.ready.loose(project_id)
        answer: dict[str, Any] = {
            "actor": membership.agent.id,
            "paused": project_id in membership.paused,
            "statuses": [s.name for s in view.statuses_of([project_id]) if s.category == TaskStatus.IN_PROGRESS],
            "milestones": [
                {"id": m.id, "tasks": m.tasks, "open": [_open(t) for t in m.open]}
                for m in view.ready.milestones(project_id)
            ],
            "loose": [_open(t) for t in loose],
            "loose_left_out": left_out,
        }
        if membership.role(project_id) == Role.PM.value:
            answer["tasks"] = []
            waits = view.waits_to_end(project_id)
            answer["pm"] = self._pm(project_id, waits)
            answer["team"] = self._team(project_id, waits)
        else:
            answer["tasks"] = self._tasks(membership.agent.id, project_id)
        # Not in the digest: each change the agent itself makes would move it.
        return {"cursor": digest(answer), **answer, "changes_left": self._a.changes_left(project_id)}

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
        """For the whole team, asked with the PM's token. `decided`: the number of the last decision on a proposal of
        the PM; `waits_to_end`: the tasks whose end was proposed; `unreported`: those whose code is not known yet."""
        view = self._a.view
        return {
            "decided": view.last_decided(project_id),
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

    def _works_in(self, project_id: int | None, code: str) -> None:
        """A viewer has nothing to run there. Told as not found here, which also ends its stream; the routes say 403."""
        if self._a.membership.role(project_id) == Role.VIEWER.value:
            raise not_found("Project", code)

    def _pm(self, project_id: int, waits: set[int]) -> dict[str, Any]:
        """What there is for the PM. A task whose end it proposed does not start it again: somebody else is asked."""
        view, me = self._a.view, self._a.membership.agent.id
        here = ProjectsIn(frozenset({project_id}))
        turn, activity = view.ready.pm_events(me, project_id)
        handover = [m for m in view.ready.handover(me, project_id) if m not in waits]
        asked = sum(t.id in waits for t in view.ready.tasks(me, project_id)) if waits else 0
        held = view.actionable(here) - asked + view.questions_waiting_for_me(here) + view.ready.unassigned(project_id)
        return {
            "turn": turn,
            "activity": activity,
            "brief": brief_hash(view.project(project_id).description),
            "handover": handover,
            "held": held + len(handover),
        }

    def session_text(self, data: SessionTextInput) -> dict[str, Any]:
        """The text of a step. A task that is not this agent's, or is finished, is not found."""
        view, membership = self._a.view, self._a.membership
        if data.task is None:
            code = (data.project or "").strip().upper()
            if membership.role(self._a.resolved.project(code)) != Role.PM.value:
                raise not_found("Project", code)
            return {"text": session_text(data.step, code)}
        task = view.task(data.task)
        role = membership.role(task.project_id)
        if task.assignee_id != membership.agent.id or not task.is_open or role in (Role.VIEWER.value, Role.PM.value):
            raise not_found("Task", data.task)
        return {"text": session_text(data.step, membership.code_of(task.project_id or 0), data.task)}

    def notes(self, data: NotesInput) -> dict[str, Any]:
        """What a session at work on a task should read now. A task that is not this agent's is not found."""
        view, me = self._a.view, self._a.membership.agent.id
        task = view.task(data.task)
        if task.assignee_id != me or self._a.membership.role(task.project_id) == Role.VIEWER.value:
            raise not_found("Task", data.task)
        found = view.ready.notes(me, data.task, data.after, MAX_NOTES)
        return {
            "notes": [
                {"event": n.event, "who": n.who or "a person", "by_a_person": n.by_a_person, "text": n.text}
                for n in found
            ]
        }

    def session(self, data: SessionInput) -> dict[str, Any]:
        """Notes what a session does, after the answer and best-effort, as presence: it is no change of the agent. An
        id another agent sent first, or a task of another project, is not found."""
        view, me = self._a.view, self._a.membership.agent.id
        project_id = self._a.resolved.project(data.project)
        self._works_in(project_id, data.project)
        if data.step == "plan" and self._a.membership.role(project_id) != Role.PM.value:
            raise not_found("Project", data.project)
        if view.sessions.owner(data.id) not in (None, me):
            raise not_found("Session", data.id)
        if data.task is not None and view.task(data.task).project_id != project_id:
            raise not_found("Task", data.task)
        steps = None if data.steps is None else [SessionStep(s.at, s.state, s.text) for s in data.steps]
        note = SessionNote(data.id, me, project_id, data.task, data.step, data.state, steps)
        now = view.now()
        self._a.later(lambda conn: SessionRepository.note(conn, note, now))
        return {"saved": True}

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool("notes", "What people wrote to a session.", NotesInput, self.notes, internal=True),
            Tool("session", "What a session is doing.", SessionInput, self.session, internal=True),
            Tool("ready", "What a runner may start now.", ReadyInput, self.ready, internal=True),
            Tool(
                "session_text",
                "The text a session starts with.",
                SessionTextInput,
                self.session_text,
                internal=True,
            ),
        ]


def _open(task: Any) -> dict[str, Any]:
    return {"id": task.id, "status_name": task.status_name, "assignee": task.assignee_id, "waits": task.waits}
