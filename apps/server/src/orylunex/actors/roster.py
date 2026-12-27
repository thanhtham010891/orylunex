"""The team a project's PM forms: its teammates, agents without a token, within the limits an admin set."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from orylunex.actors.models import MAX_ABOUT_LENGTH, MODELS, NOBODY, Team, TeamLimits, Teammate, clean_specialty
from orylunex.actors.repository import ActorRepository
from orylunex.actors.roster_repository import RosterRepository
from orylunex.actors.service import MAX_ACTORS, free_public_id
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import InvalidError, NotFoundError
from orylunex.core.patch import changed_by_someone, expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_required

MAX_MADE = 30
"""How many teammates are ever made in a project, but for those dismissed without a trace: each stays as an actor, kept
for its history."""
MAX_GIVEN_NAME = 24
# Without a dot: the full name adds one and the project's code, and a number when that is taken; 40 characters hold all.
GIVEN_NAME = re.compile(rf"[A-Za-z][A-Za-z0-9_-]{{0,{MAX_GIVEN_NAME - 1}}}")
GIVEN_NAME_RULE = f"1-{MAX_GIVEN_NAME} letters, digits, '_' or '-', starting with a letter, and not 'none'"

HandOver = Callable[[int, int, int | None], int]
"""(project id, from, to) -> how many: gives an actor's unfinished tasks of a project to another (services.py)."""


@dataclass(frozen=True)
class Wanted:
    """One teammate as its PM wants it: `actor_id` of one already there, or the `name` of a new one."""

    actor_id: int | None
    name: str | None
    specialty: str | None
    about: str
    model: str


@dataclass(frozen=True)
class TeamChange:
    """`team`: the teammates after the change. `made`: the ids of the new ones; `changed`: those of the changed;
    `dismissed`: (name, how many unfinished tasks went to the PM)."""

    team: list[Teammate]
    made: set[int] = field(default_factory=set)
    changed: set[int] = field(default_factory=set)
    dismissed: list[tuple[str, int]] = field(default_factory=list)


class RosterService:
    def __init__(
        self, roster: RosterRepository, actors: ActorRepository, *, hand_over: HandOver, clock: Clock = utcnow
    ):
        self._roster = roster
        self._actors = actors
        self._unit = roster.atomic
        self._hand_over = hand_over
        self._clock = clock

    @unit_of_work
    def set_team(self, project_id: int, wanted: Sequence[Wanted]) -> TeamChange:
        """Makes the teammates of a project those of `wanted`: the new ones are made, the others changed, and those
        left out dismissed. All of it, or nothing. One an admin disabled is not the PM's to use, change or dismiss."""
        limits = self._limits(project_id)
        before = {t.id: t for t in self._working(project_id)}
        cleaned = _clean(wanted, before, limits)
        kept = {w.actor_id for w in cleaned}
        dismissed = [(t.name, self._dismiss(project_id, t)) for t in before.values() if t.id not in kept]
        changed = set()
        for w in cleaned:
            if w.actor_id is None:
                continue
            old = before[w.actor_id]
            if (old.specialty, old.about, old.model) != (w.specialty, w.about, w.model):
                self._roster.change(project_id, old.id, specialty=w.specialty, about=w.about, model=w.model)
                changed.add(old.id)
        made = {self._make(project_id, limits, w) for w in cleaned if w.actor_id is None}
        return TeamChange(self._working(project_id), made, changed, dismissed)

    def _working(self, project_id: int) -> list[Teammate]:
        return [t for t in self._roster.teammates(project_id) if not t.disabled]

    def _limits(self, project_id: int) -> TeamLimits:
        limits = self._roster.limits(project_id)
        if limits is None:
            raise NotFoundError(f"Project {project_id} not found")
        return limits

    # ---------------- by people ----------------

    def team(self, project_id: int) -> Team:
        with self._roster.snapshot():
            limits = self._limits(project_id)
            pm = self._actors.pms_of([project_id]).get(project_id)
            return Team(
                limits=limits,
                lead=self._actors.get(pm[0]) if pm else None,
                teammates=self._roster.teammates(project_id),
                version=limits.project_version,
                unfinished=self._actors.unfinished_tasks(project_id),
            )

    @unit_of_work
    def set_limits(
        self, project_id: int, expected_version: int | None, teammates: int, models: tuple[str, ...]
    ) -> Team:
        """What an admin allows the PM from its next change of the team on: who is over it stays until then."""
        now, chosen = self.team(project_id), tuple(m for m in MODELS if m in models)
        what = f"Project {project_id}"
        expect_version(now, expected_version, what)
        if (now.limits.teammates, now.limits.models) == (teammates, chosen):
            return now
        if not self._roster.set_limits(project_id, now.version, teammates, chosen, self._clock()):
            raise changed_by_someone(what, self.team(project_id))
        return self.team(project_id)

    @unit_of_work
    def dismiss(self, project_id: int, actor_id: int) -> int:
        """One teammate leaves, as when its PM leaves it out. How many unfinished tasks went to the PM."""
        self._limits(project_id)
        teammate = next((t for t in self._roster.teammates(project_id) if t.id == actor_id), None)
        if teammate is None:
            raise NotFoundError(f"Actor {actor_id} is not a teammate of project {project_id}")
        return self._dismiss(project_id, teammate)

    # ---------------- the changes ----------------

    def _make(self, project_id: int, limits: TeamLimits, wanted: Wanted) -> int:
        if len(self._actors.list()) >= MAX_ACTORS:  # said without a number, which would tell of other projects
            raise InvalidError("No teammate can be added now")
        name = self._free_name(f"{wanted.name}.{limits.code.lower()}")
        return self._roster.add(
            project_id,
            name,
            free_public_id(self._actors),
            self._clock(),
            specialty=wanted.specialty,
            about=wanted.about,
            model=wanted.model,
        )

    def _free_name(self, name: str) -> str:
        """`name`, or with the first free number: a refusal would tell that another project has it."""
        free, n = name, 1
        while self._actors.by_name(free) is not None:
            n += 1
            free = f"{name}-{n}"
        return free

    def _dismiss(self, project_id: int, teammate: Teammate) -> int:
        """Ends a teammate's membership; its unfinished tasks go to the PM, or to nobody without an active one. One this
        project made, and that left no trace, is removed; any other keeps its name in the history."""
        used = self._actors.has_traces(teammate.id) or self._roster.is_mentioned(teammate.id)
        pm, _ = self._actors.project_states([project_id])[project_id]
        moved = self._hand_over(project_id, teammate.id, pm)
        self._roster.end(project_id, teammate.id)
        if teammate.made_by_project == project_id and not used:
            self._actors.remove(teammate.id)
            self._roster.forget_made(project_id)
        return moved


def _clean(wanted: Sequence[Wanted], before: dict[int, Teammate], limits: TeamLimits) -> list[Wanted]:
    """The list, checked as a whole before anything changes."""
    code = limits.code
    if len(wanted) > limits.teammates:
        raise InvalidError(f"{code} may have {limits.teammates} teammates at once: an admin sets this limit")
    if limits.made + sum(w.actor_id is None for w in wanted) > MAX_MADE:
        raise InvalidError(f"{MAX_MADE} teammates at most are ever made in {code}: change those it has instead")
    kept = {w.actor_id for w in wanted if w.actor_id is not None}
    names = {before[i].name.lower() for i in kept if i in before}
    cleaned: list[Wanted] = []
    ids: set[int] = set()
    for w in wanted:
        if (w.actor_id is None) == (w.name is None):
            raise InvalidError("Give the id of a teammate already there, or the name of a new one")
        name = None
        if w.actor_id is not None:
            if w.actor_id not in before:
                raise InvalidError(f"Actor {w.actor_id} is not a teammate of {code}")
            if w.actor_id in ids:
                raise InvalidError(f"Actor {w.actor_id} is given twice")
            ids.add(w.actor_id)
            label = before[w.actor_id].name
        else:
            name = label = _given_name(w.name or "")
            full = f"{name}.{code}".lower()
            if full in names:
                raise InvalidError(f"{name} is in the team already, or given twice: use its id, or another name")
            names.add(full)
        if w.model not in limits.models:
            raise InvalidError(f"{label}: the models allowed in {code} are {', '.join(limits.models)}")
        about = clean_required(w.about, f"{label}: what it is for", MAX_ABOUT_LENGTH)
        cleaned.append(Wanted(w.actor_id, name, clean_specialty(w.specialty), about, w.model))
    return cleaned


def _given_name(name: str) -> str:
    name = name.strip()
    if not GIVEN_NAME.fullmatch(name) or name.lower() == NOBODY:
        raise InvalidError(f"A teammate's name is {GIVEN_NAME_RULE}")
    return name
