"""What the Activity page and the activity feed read."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from orylunex.actors.models import Actor, ActorKind, Role
from orylunex.actors.repository import ActorRepository
from orylunex.core.clock import OrgTime
from orylunex.core.errors import NotFoundError
from orylunex.core.waiting import cutoff
from orylunex.history.models import TaskEvent
from orylunex.history.repository import EventRepository, FeedKind
from orylunex.tasks.models import ANY_PROJECT, ProjectFilter, ProjectsIn
from orylunex.tasks.whose import WhoseRepository
from orylunex.team.models import WORKING_ON_SHOWN, AgentPresence, Presence, PresenceState, TeamMember
from orylunex.team.ready import ReadyRepository
from orylunex.team.repository import PresenceRepository, TeamRepository
from orylunex.team.sessions import UNHEARD_AFTER, SessionRepository, ShownSession

# The warnings of a project's health.
STALE_AFTER = timedelta(hours=24)
BOUNCING_WITHIN = timedelta(days=7)
BOUNCING_TIMES = 4


WORKING_WITHIN = timedelta(minutes=15)
"""An agent run by hand that called a tool within this is working."""
GONE_AFTER = timedelta(minutes=15)
"""A runner asks at least every 5 minutes (runner/loop.py): one that missed three is gone."""


def presence_state(row: Presence | None, now: datetime) -> PresenceState:
    """Of an agent no runner says is at work. Working: it called a tool within 15 minutes, and no runner asked for it
    since. Waiting: not working, and its runner asked within 15 minutes. Not seen: neither."""
    if row is None:
        return "not_seen"
    by_hand = row.tool_at is not None and (row.asked_at is None or row.tool_at >= row.asked_at)
    if by_hand and row.tool_at is not None and now - row.tool_at <= WORKING_WITHIN:
        return "working"
    if row.asked_at is not None and now - row.asked_at <= GONE_AFTER:
        return "waiting"
    return "not_seen"


def teammate_state(leads: list[Presence | None], now: datetime) -> PresenceState:
    """Of a teammate no runner says is at work. It works in the sessions of a runner only, so it waits as long as the
    runner of its PM asks: `leads`, the rows of the PMs of its projects."""
    asked = [row.asked_at for row in leads if row is not None and row.asked_at is not None]
    return "waiting" if any(now - at <= GONE_AFTER for at in asked) else "not_seen"


@dataclass
class Health:
    """What a PM reads of how one project goes, beyond its counts: task ids, the most urgent first, and totals."""

    blocked: int
    blocked_by_outside: int
    stale: list[int]
    stale_total: int
    bouncing: list[int]
    bouncing_total: int


MAX_UNSEEN = 200  # as many as are given to somebody at once (tasks/bulk.py)


@dataclass
class LeftToPeople:
    """`unseen`: the newest tasks that people gave to nobody, which the PM does not see, of `total`. `held`: the
    milestones of agents of which only tasks of people are left, with these."""

    pm: Actor | None = None
    total: int = 0
    unseen: list[dict[str, Any]] = field(default_factory=list)
    held: list[tuple[dict[str, Any], list[dict[str, Any]]]] = field(default_factory=list)


class TeamQueries:
    def __init__(
        self,
        team: TeamRepository,
        events: EventRepository,
        actors: ActorRepository,
        *,
        org_time: OrgTime,
        presence: PresenceRepository,
        ready: ReadyRepository,
        sessions: SessionRepository,
        whose: WhoseRepository,
    ):
        """`ready`: what a runner may start (team/ready.py), read as it is; `sessions`: what it runs."""
        self._team = team
        self._presence = presence
        self.ready = ready
        self.sessions = sessions
        self._events = events
        self._actors = actors
        self._whose = whose
        self._org_time = org_time
        self._clock = org_time.clock

    def _start_of_today(self) -> str:
        """The start of the org's day, as an instant in UTC like the stored ones."""
        return self._org_time.start_of(self._org_time.today()).isoformat()

    def left_to_people(self, project_id: int, task_id: int | None = None) -> LeftToPeople:
        """Of a project with an active PM: what its agents leave alone, and what of their work waits for it. With
        `task_id`: only whether they do not see that task."""
        states = self._actors.project_states([project_id])
        if project_id not in states:
            raise NotFoundError(f"Project {project_id} not found")
        pm = self._actors.get(states[project_id][0] or 0)
        if pm is None:
            return LeftToPeople()
        unseen = self._whose.unseen(project_id, pm.id)
        if task_id is not None:
            unseen = [i for i in unseen if i == task_id]
            return LeftToPeople(pm, len(unseen), self._team.named(unseen))
        held = self.ready.held(project_id)
        names = {t["id"]: t for t in self._team.named([i for m, tasks in held for i in (m, *tasks)])}
        return LeftToPeople(
            pm,
            len(unseen),
            self._team.named(unseen[:MAX_UNSEEN]),
            [(names[m], [names[t] for t in tasks]) for m, tasks in held],
        )

    def members(self, project: ProjectFilter = ANY_PROJECT) -> list[TeamMember]:
        """Every actor with its work (in one project, or in Home, if given): the people first, then the agents, the
        latest active first (those never active last, by name). Of one project, or of Home, only the
        agents that are in it, or did something there."""
        questions = self._team.waiting_questions(cutoff(self._clock()), project)
        found = self._members(self._actors.list(), project, questions)
        if project is ANY_PROJECT:
            return found
        return [
            m
            for m in found
            if m.actor.kind != ActorKind.AGENT or project in m.actor.projects or m.last_activity or m.unfinished
        ]

    def of_project(self, project: ProjectsIn, actors: list[Actor]) -> list[TeamMember]:
        """The figures of `actors`, the team of the one project of `project`, counted there only (as its cards), but
        with every waiting question each one asked there, whoever it waits for: what its PM reads.
        A member whose only activity is elsewhere has no last activity."""
        return self._members(actors, project, self._team.asked_waiting(project))

    def health(self, project_id: int, inside: ProjectsIn, limit: int) -> Health:
        """Of one project: its blocked tasks (and how many wait for a task `inside` does not have), the tasks
        in progress an agent left alone for 24 hours, and those whose assignee changed 4 times in 7 days, counted
        over that project only."""
        now = self._clock()
        blocked, outside = self._team.blocked(project_id, inside)
        stale, stale_total = self._team.stale(project_id, (now - STALE_AFTER).astimezone(UTC).isoformat(), limit)
        since = (now - BOUNCING_WITHIN).astimezone(UTC).isoformat()
        bouncing, bouncing_total = self._team.bouncing(project_id, since, BOUNCING_TIMES, limit, inside.hidden)
        return Health(blocked, outside, stale, stale_total, bouncing, bouncing_total)

    def wake_reasons(
        self, me: int, marks: list[tuple[int, int, str]], hidden: frozenset[int], named: frozenset[int]
    ) -> list[str]:
        """What is new for the agent `me` since its marks, (project id, event id, role) of its member projects; the
        reasons that come from the history only. `hidden`: the tasks it does not see; `named`: those its Briefs
        name."""
        return self._team.reasons(me, marks, cutoff(self._clock()), hidden, named)

    def actionable_counts(self, pairs: list[tuple[int, int]]) -> dict[int, int]:
        """By agent, over its (agent id, project id) pairs: the tasks it can act on (TeamRepository)."""
        return self._team.actionable_counts(pairs)

    def presence(self, project: int | None = None) -> list[AgentPresence]:
        """Every agent (of `project`, when given) as its card shows it: its state, when it was last seen, and
        whether `has_work` would find work for it now, counted over its active projects (not paused;
        only `project`, when given): never for a disabled agent, which cannot connect. The same number of statements for
        any number of agents."""
        now = self._clock()
        agents = [
            a for a in self._actors.list() if a.kind == ActorKind.AGENT and (project is None or project in a.projects)
        ]
        states = self._actors.project_states({p for a in agents for p in a.projects})
        paused = {p for p, (_, stopped) in states.items() if stopped}
        pms = {p: pm for p, (pm, _) in states.items() if pm is not None}
        rows = self._presence.of({a.id for a in agents} | set(pms.values()))

        def state(agent: Actor) -> PresenceState:
            if agent.id in at_work:
                return "working"
            if agent.disabled_at is not None:
                return "not_seen"
            if agent.projects and all(role == Role.TEAMMATE.value for role in agent.projects.values()):
                return teammate_state([rows.get(pms[p]) for p in agent.projects if p in pms], now)
            return presence_state(rows.get(agent.id), now)

        active = [
            (a.id, p, role)
            for a in agents
            if a.disabled_at is None
            for p, role in a.projects.items()
            if p not in paused and (project is None or p == project)
        ]
        counts = self._team.actionable_counts([(a, p) for a, p, _ in active])
        waiting = self._team.pm_waiting(cutoff(now), [(a, p) for a, p, role in active if role == Role.PM.value])
        at_work = self.sessions.at_work((a.id for a in agents), now)
        seen = {i: row.called_at for i, row in rows.items() if row.called_at is not None}
        return [
            AgentPresence(
                a.id,
                state(a),
                seen.get(a.id),
                max(0, (now - seen[a.id]) // timedelta(minutes=1)) if a.id in seen else None,
                counts.get(a.id, 0) + waiting.get(a.id, 0) > 0,
            )
            for a in agents
        ]

    def shown_sessions(self) -> list[tuple[ShownSession, int, bool]]:
        """The sessions of runners people should know of, each with the minutes since it began, or since it was last
        heard of; and whether it still is."""
        now = self._clock()
        found = []
        for session in self.sessions.shown(now):
            heard = session.state != "running" or now - session.seen_at <= UNHEARD_AFTER
            since = session.started_at if heard and session.state == "running" else session.seen_at
            found.append((session, max(0, (now - since) // timedelta(minutes=1)), heard))
        return found

    def _members(self, actors: list[Actor], project: ProjectFilter, questions: dict[int, int]) -> list[TeamMember]:
        work = self._team.work(self._start_of_today(), project)
        working_on = self._team.working_on(WORKING_ON_SHOWN, project)
        last = self._team.last_events(project)
        members = []
        for actor in actors:
            in_progress, unfinished, done_today = work.get(actor.id, (0, 0, 0))
            members.append(
                TeamMember(
                    actor=actor,
                    working_on=working_on.get(actor.id, []),
                    in_progress=in_progress,
                    unfinished=unfinished,
                    done_today=done_today,
                    waiting_questions=questions.get(actor.id, 0),
                    last_activity=last.get(actor.id),
                )
            )

        def order(member: TeamMember) -> tuple[bool, int, str]:
            newest = member.last_activity[0].id if member.last_activity else None
            return (member.actor.kind != ActorKind.HUMAN, -(newest or 0), member.actor.name.lower())

        return sorted(members, key=order)

    def activity(
        self,
        limit: int,
        before: int | None = None,
        actor_id: int | None = None,
        project_id: int | Literal["none"] | None = None,
        *,
        after: int | None = None,
        kind: FeedKind | None = None,
    ) -> list[tuple[TaskEvent, str]]:
        """The events of every task, newest first, with their task's title: older than `before`, newer than `after`,
        by one actor (the first admin: also what was recorded without an author before people signed in), of one project
        ("none": of Home), of one kind: the conversation, the changes of status or those of assignee."""
        if actor_id is not None and self._actors.get(actor_id) is None:
            raise NotFoundError(f"Actor {actor_id} not found")
        legacy = actor_id is not None and actor_id == self._actors.first_admin_id()
        return self._events.feed(limit, before, actor_id, project_id, after=after, kind=kind, legacy=legacy)

    def latest(self) -> int:
        """The id of the newest event: a page asks for it to learn that something changed."""
        return self._events.latest_id()
