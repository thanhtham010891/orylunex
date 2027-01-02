"""Runs the call of a proposal once it is agreed, as its proposer, who is not there: another agent or a person is,
perhaps in the web process. The same guard, tool and checks as any call; what it changes is compared with what was
proposed, and anything else is undone."""

from collections.abc import Callable
from typing import Any

from orylunex.actors.models import Actor, ActorKind, Role
from orylunex.actors.repository import ActorRepository
from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.effects import Effect, first_difference
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.errors import PausedError, PersonsTaskError, ToolError
from orylunex.assistant.features import Features
from orylunex.assistant.roles import tools_for
from orylunex.assistant.toolbox import Replay, Toolbox
from orylunex.core.db import Database
from orylunex.proposals.models import Proposal, Shown
from orylunex.proposals.repository import WorkRepository
from orylunex.proposals.service import AgentsPausedError, CannotRunError, MergingError

PERSONS_NOW = "Task {id} is a person's now: agents leave it as it is"
PLACES = ("place", "before")
NAMES_OF_A_PAGE = {"description": "text", "place": "below"}
GONE = "{name} is no longer the PM of this project"


class _Undo(Exception):
    pass


class ToolExecutor:
    """One per process and database; what it builds lives for one call, as the proposer's rights may change."""

    def __init__(self, db: Database, features: Callable[[Database, Actor], Features]):
        self._db = db
        self._features = features

    def run(self, proposal: Proposal) -> None:
        with self._db.transaction():
            replay, features = self._replay(proposal, trial=False)
            different = _difference(proposal, replay)
            if different is not None:
                raise CannotRunError(different)
            for effect in replay.effects:
                if effect.task_id is not None and "description" in effect.fields:
                    features.work.text_agreed(effect.task_id)

    def show(self, proposal: Proposal) -> Shown:
        shown = Shown()
        try:
            with self._db.transaction():
                agreed = self._agreed_texts(proposal)  # finishing a task forgets it
                replay, features = self._replay(proposal, trial=True)
                shown = Shown(
                    changes=_Display(features).changes(replay.effects),
                    problem=_difference(proposal, replay),
                    texts=_texts(features, replay.effects, agreed),
                    plan=_plan(replay.result) if proposal.tool == "create_plan" else None,
                )
                raise _Undo
        except _Undo:
            return shown
        except (CannotRunError, MergingError) as exc:
            return Shown(problem=str(exc))

    def _agreed_texts(self, proposal: Proposal) -> dict[int, str]:
        named = {t for touch in proposal.basis.touches for t in touch.tasks} if proposal.basis else set()
        work = WorkRepository(self._db).of(named)
        return {i: w.agreed_text for i, w in work.items() if w.agreed_text is not None}

    def _replay(self, proposal: Proposal, *, trial: bool) -> tuple[Replay, Features]:
        """`trial`: of a paused project too, which can still be read."""
        actors = ActorRepository(self._db)
        agent = actors.get(proposal.proposer["id"])
        project_id = proposal.project_id
        pm, paused = actors.project_states([project_id]).get(project_id, (None, False))
        if agent is None or agent.kind != ActorKind.AGENT or pm != agent.id:
            raise CannotRunError(GONE.format(name=proposal.proposer["name"]))
        if paused and not trial:
            raise AgentsPausedError("The agents of this project are paused: resume them first")
        code = next(c for p, _, c in actors.memberships(agent.id) if p == project_id)
        membership = Membership(agent, {project_id: Role.PM.value}, {code.upper(): project_id}, {project_id: pm})
        features = self._features(self._db, agent)
        access = Access(features)
        toolbox = Toolbox(
            self._db,
            features.settings.refresh,
            tools_for(access, membership),
            access=access,
            membership_now=lambda: membership,
            ledger=None,
            gate=None,
        )
        try:
            return toolbox.replay(proposal.tool, proposal.call or {}), features
        except PausedError as exc:
            raise AgentsPausedError(str(exc)) from None
        except PersonsTaskError as exc:
            raise CannotRunError(PERSONS_NOW.format(id=exc.task_id)) from None
        except ToolError as exc:
            raise CannotRunError(str(exc)) from None


def _difference(proposal: Proposal, replay: Replay) -> str | None:
    return None if proposal.basis is None else first_difference(proposal.basis.steps, replay.basis.steps)


def _texts(features: Features, effects: list[Effect], agreed: dict[int, str]) -> list[dict[str, Any]]:
    """Of the tasks that would be finished, those whose text an agent changed since it was agreed."""
    closed = [e.task_id for e in effects if e.closes and e.task_id is not None]
    return [
        {"task": t.stored_id, "agreed": agreed[t.stored_id], "now": t.description}
        for t in features.queries.many(closed)
        if agreed.get(t.stored_id, t.description) != t.description
    ]


def _plan(result: dict[str, Any]) -> dict[str, Any]:
    """What `create_plan` says of the plan, its new tasks by their place among those it makes (from 1)."""
    places = {task["ref"]: n for n, task in enumerate(result["tasks"], 1)}

    def named(task: int | str) -> dict[str, int]:
        return {"new": places[task]} if isinstance(task, str) else {"task": task}

    path = result.get("critical_path", {})
    return {
        "working_days": path.get("working_days", 0),
        "critical_path": [named(t) for t in path.get("tasks", [])],
        "last_due_date": result.get("last_due_date"),
        "without_due_date": [named(ref) for ref in result.get("without_due_date", [])],
        "conflicts": [
            {
                "of": named(c["task"]),
                "starts": c["starts"],
                "waits_for": named(c["blocker"]),
                "blocker_due": c["blocker_due"],
            }
            for c in result.get("conflicts", [])
        ],
        "conflicts_left_out": result.get("conflicts_left_out") or 0,
    }


class _Display:
    """Changes as a reader sees them: people, agents and statuses by name."""

    def __init__(self, features: Features):
        self._f = features

    def changes(self, effects: list[Effect]) -> list[dict[str, Any]]:
        shown = [e for e in effects if e.act != "say"]
        ids = {v for e in shown for v in e.fields.get("assignee_id", ()) if v is not None}
        self._people = {a.id: a.name for a in self._f.actors.many(ids)}
        places = [v for e in shown for name in PLACES for v in e.fields.get(name, ()) if v is not None]
        self._pages = {p.id: p.title for p in self._f.wiki.titles(places)}
        projects = {e.project_id for e in shown if e.project_id is not None}
        self._statuses = {s.id: s.name for s in self._f.projects.statuses_of(projects)}
        return [
            {
                "act": e.act,
                "task": e.task_id,
                "page": e.page_id,
                "new": e.new,
                "title": e.title,
                "milestone": e.milestone,
                "fields": [
                    {"name": self._name(e, name), "before": self._text(name, old), "after": self._text(name, new)}
                    for name, (old, new) in e.fields.items()
                ],
                "blocked_by": e.blocker,
                "blocked_by_new": e.new_blocker,
            }
            for e in shown
        ]

    @staticmethod
    def _name(effect: Effect, field: str) -> str:
        """As the tool that changes it calls it."""
        return field.removesuffix("_id") if effect.page_id is None else NAMES_OF_A_PAGE.get(field, field)

    def _text(self, name: str, value: Any) -> str | None:
        if value is None:
            return None
        if name == "assignee_id":
            return self._people.get(value)
        if name in PLACES:
            return self._pages.get(value)
        if name == "status":
            return self._statuses.get(value, str(value))
        return ", ".join(value) if isinstance(value, list) else str(value)
