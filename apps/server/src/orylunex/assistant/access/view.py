"""Barrier 2, the reads: everything a tool reads goes through
`MemberView`, whose every list, count and walk is limited to the agent's projects, in SQL before any LIMIT. Tools never
hold a service."""

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any

from orylunex.actors.models import Actor, ActorKind, Role
from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.pages import PageView
from orylunex.assistant.access.redact import Redactor
from orylunex.assistant.access.rights import Rights
from orylunex.assistant.errors import ALREADY_ANSWERED, CANNOT_TAKE_WORK, NOW_OWNERS, ToolError, not_found
from orylunex.assistant.features import Features
from orylunex.assistant.views import brief, task_row
from orylunex.attachments.models import Attachment
from orylunex.core.errors import NotFoundError
from orylunex.core.text import mentioned_ids
from orylunex.history.models import ProjectEvent, TaskEvent
from orylunex.projects.models import Project, ProjectStatus
from orylunex.proposals.models import Merge, Proposal, Shown
from orylunex.questions.models import Question
from orylunex.tasks.models import Page, ProjectsIn, Task, TaskSearch
from orylunex.team.models import TeamMember
from orylunex.team.queries import Health
from orylunex.team.ready import ReadyRepository
from orylunex.team.sessions import SessionRepository
from orylunex.timeline.models import Conflict, Plan

MAX_LINKED = 30
MAX_SESSION_COMMENTS = 500


def _active_person(actor: Actor) -> bool:
    return actor.kind == ActorKind.HUMAN and actor.disabled_at is None


class MemberView:
    def __init__(self, features: Features, membership: Membership, *, everything: bool = False, own: int | None = None):
        self._f = features
        self.membership = membership
        self.rights = Rights(features, membership, everything=everything, own=own)
        self.lookup = Lookup(features, self.rights)
        self.pages = PageView(features, membership, self.rights)
        self._redact = Redactor(membership, self.lookup)

    @property
    def everywhere(self) -> ProjectsIn:
        """Every project of the agent, without the tasks hidden from it."""
        return self.rights.within(self.membership.projects)

    # ---------------- the organization's settings ----------------

    def today(self) -> date:
        return self._f.queries.today()

    def timezone(self) -> str:
        return self._f.settings.timezone()

    def working_days(self) -> frozenset[int]:
        return self._f.settings.working_days()

    def holidays(self, start: date, end: date) -> dict[date, str]:
        return self._f.settings.holiday_dates(start, end)

    def trash_retention_days(self) -> int:
        return self._f.settings.trash_retention_days()

    # ---------------- projects ----------------

    def projects(self) -> list[Project]:
        """The agent's projects, by name."""
        found = self._f.projects.many(self.membership.projects)
        return sorted(found, key=lambda p: (p.name.casefold(), p.id or 0))

    def task_counts(self) -> dict[int, dict[str, int]]:
        return self._f.projects.task_counts(among=self.membership.projects, hidden=self.rights.hidden)

    def not_shown(self, project_id: int) -> int:
        """How many tasks of a project people gave to nobody and its PM does not see: to the PM only."""
        return self.rights.not_shown(project_id) if self.membership.is_pm(project_id) else 0

    def statuses_of(self, project_ids: list[int]) -> list[ProjectStatus]:
        return self._f.projects.statuses_of([p for p in project_ids if p in self.membership.projects])

    def project(self, project_id: int) -> Project:
        """A member project, with its description in full: its Brief."""
        if project_id not in self.membership.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        return self._f.projects.get(project_id)

    def last_brief_change(self, project_id: int) -> ProjectEvent | None:
        """Who last changed a member project's Brief, and when."""
        if project_id not in self.membership.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        return self._f.projects.last_brief_change(project_id)

    # ---------------- tasks ----------------

    def find(self, search: TaskSearch, page: Page) -> tuple[list[Task], int]:
        """A page of the active tasks of `search.project`, a ProjectsIn of member projects, and how many there are in
        all."""
        self._inside(search.project)
        return self._f.queries.query(search, page), self._f.queries.count(search)

    def _inside(self, project: Any) -> None:
        if not isinstance(project, ProjectsIn) or not project.ids <= self.membership.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        if not project.hidden >= self.rights.hidden:
            raise RuntimeError("A member view leaves out what is hidden from the agent")

    def task(self, task_id: int) -> Task:
        """A member task, already checked by the input guard."""
        task = self._f.queries.get(task_id)
        if not self.everywhere.has(task):
            raise not_found("Task", task_id)
        return task

    def tasks(self, task_ids: list[int]) -> list[Task]:
        """The member tasks among `task_ids`, in id order."""
        return [t for t in self._f.queries.many(task_ids) if self.everywhere.has(t)]

    def rows(self, tasks: list[Task]) -> list[dict[str, Any]]:
        """Tasks as rows of a list, each with the number of its links to tasks the agent does not see."""
        ids = [t.stored_id for t in tasks]
        mine = self.membership.projects
        statuses = {s.id: s for s in self._f.projects.statuses_of({t.project_id for t in tasks if t.project_id})}
        blockers = self._f.dependencies.blocker_counts(ids)
        assignees = {a.id: a.name for a in self._f.actors.many({t.assignee_id for t in tasks if t.assignee_id})}
        blocked_by, blocks = self._f.dependencies.outside_counts(ids, self.everywhere)
        mentioned_in = self._f.mentions.outside_counts(ids, self.everywhere)
        today = self.today()
        return [
            task_row(
                t,
                today=today,
                code=self.membership.code_of(t.project_id) if t.project_id in mine else None,
                status=statuses.get(t.status_id),
                assignee=assignees.get(t.assignee_id) if t.assignee_id else None,
                # An unfinished blocker it does not see still blocks it: this tells that much, and no more.
                blocked=t.is_open and bool(blockers.get(t.stored_id, {}).get("open")),
                outside={
                    "blocked_by_outside": blocked_by.get(t.stored_id, 0),
                    "blocks_outside": blocks.get(t.stored_id, 0),
                    "mentioned_in_outside": mentioned_in.get(t.stored_id, 0),
                },
            )
            for t in tasks
        ]

    def links(self, task: Task) -> dict[str, Any]:
        """The links of a member task to other member tasks: listed (the newest MAX_LINKED of each kind) and counted.
        Its links to tasks it does not see are only counted, in its row."""
        mine = self.everywhere
        blocked_by = [t for t in self._f.dependencies.list(task.stored_id)[0] if mine.has(t)]
        blocks, blocks_total, _ = self._f.dependencies.blocking_within(task.stored_id, mine, MAX_LINKED)
        mentions, mentioned_in, mentioned_in_total, _ = self._f.mentions.within(task.stored_id, mine, MAX_LINKED)
        return {
            "blocked_by": [brief(t) for t in blocked_by],
            "blocks": [brief(t) for t in blocks],
            "blocks_left_out": max(0, blocks_total - len(blocks)) or None,
            "mentions": [brief(t) for t in mentions[:MAX_LINKED]],
            "mentions_left_out": max(0, len(mentions) - MAX_LINKED) or None,
            "mentioned_in": [brief(t) for t in mentioned_in],
            "mentioned_in_left_out": max(0, mentioned_in_total - len(mentioned_in)) or None,
        }

    def history(self, task_id: int, limit: int, without: tuple[str, ...]) -> tuple[list[TaskEvent], int]:
        """The newest events of a member task, redacted, and how many it has."""
        events, total = self._f.queries.history(task_id, limit, without=without)
        return self._redact.events(events), total

    def times_back(self, task_id: int) -> int:
        """How often a member task was given back as it just was, between the same two."""
        return self._f.queries.times_back(task_id)

    def comments(self, task_id: int, limit: int) -> tuple[list[TaskEvent], int]:
        return self._f.comments.newest(task_id, limit)

    def session_comments(self, task_id: int) -> tuple[list[TaskEvent], int]:
        """The newest MAX_SESSION_COMMENTS comments, those of people first, the newest first in each; and how many in
        all: what a session without any other memory reads."""
        found, total = self._f.comments.newest(task_id, MAX_SESSION_COMMENTS)
        return sorted(found, key=lambda e: e.actor is not None and e.actor["kind"] == ActorKind.AGENT), total

    def questions(self, task_id: int, limit: int) -> tuple[list[Question], int]:
        return self._f.questions.of_task(task_id, limit)

    def attachments(self, task_id: int) -> list[Attachment]:
        return self._f.attachments.list(task_id)

    def attachment(self, task_id: int, attachment_id: int) -> Attachment:
        """An attachment of a member task; not found if it is another task's."""
        if self.lookup.attachments([attachment_id]).get(attachment_id) not in self.membership.projects:
            raise not_found("Attachment", attachment_id)
        try:
            return self._f.attachments.get(task_id, attachment_id)
        except NotFoundError:
            raise not_found("Attachment", attachment_id) from None

    def read_file(self, attachment: Attachment) -> bytes:
        return self._f.attachments.read_file(attachment)

    # ---------------- plans ----------------

    def plan(self, project_id: int) -> tuple[Plan, list[Conflict], int]:
        """The timeline of a member project, with the tasks the agent does not see (`sees`), as they move the dates; its
        date conflicts between tasks it sees, and how many others there are."""
        if project_id not in self.membership.projects:
            raise RuntimeError("A member view plans the agent's projects only")
        plan = self._f.timeline.build(project_id)
        return (plan, *self.split_conflicts(plan.conflicts))

    def split_conflicts(self, conflicts: list[Conflict]) -> tuple[list[Conflict], int]:
        where = self.lookup.active_tasks({i for c in conflicts for i in (c.task.id, c.blocker.id)})
        mine = self.membership.projects
        inside = [c for c in conflicts if where.get(c.blocker.id) in mine and where.get(c.task.id) in mine]
        return inside, len(conflicts) - len(inside)

    def sees(self, task_id: int) -> bool:
        """Of a task of a member project, as its plan names it."""
        return task_id not in self.rights.hidden

    # ---------------- actors ----------------

    def team(self) -> list[Actor]:
        """The active people, and the agents that share a project with this one."""
        mine = self.membership.projects
        return [a for a in self._f.actors.list() if _active_person(a) or set(a.projects) & mine]

    def team_of(self, project_id: int) -> list[Actor]:
        """The team of one member project: the active people, and the agents that are members of it (each with its role
        there in `projects`), never an agent of another project only."""
        if project_id not in self.membership.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        return [a for a in self._f.actors.list() if _active_person(a) or project_id in a.projects]

    def team_status(self, project_id: int) -> list[TeamMember]:
        """The team of one member project with its work there, counted over that project only."""
        here = self.rights.within(frozenset({project_id}))
        return self._f.team.of_project(here, self.team_of(project_id))

    def health(self, project_id: int, limit: int) -> tuple[dict[str, Any], Health]:
        """How one member project goes: its counts, and its blocked, stale and bouncing tasks, over that project
        only; a blocker the agent does not see is only counted."""
        if project_id not in self.membership.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        stats = self._f.queries.stats(self.today(), self.rights.within(frozenset({project_id})))
        return stats, self._f.team.health(project_id, self.everywhere, limit)

    def actor(self, actor_id: int) -> Actor | None:
        return self._f.actors.get(actor_id)

    def assignable(self, project_id: int, actor_id: int | None) -> None:
        """An agent assigns a task of a project to an active person or to an agent of that project only; anyone else is
        not found, as an actor that does not exist. A disabled agent is refused: the task would
        wait for nobody."""
        if actor_id is None:
            return
        actor = self._f.actors.get(actor_id)
        if actor is None or (not _active_person(actor) and project_id not in actor.projects):
            raise not_found("Actor", actor_id)
        if actor.kind == ActorKind.AGENT and actor.disabled_at is not None:
            raise ToolError(CANNOT_TAKE_WORK.format(id=actor_id))

    # ---------------- the agent's own work ----------------

    @property
    def ready(self) -> ReadyRepository:
        """What a runner may start: each read is of one project, which the input guard checked."""
        return self._f.team.ready

    @property
    def sessions(self) -> SessionRepository:
        """What the sessions of runners do."""
        return self._f.team.sessions

    def now(self) -> datetime:
        return self._f.clock()

    def waiting(self, projects: ProjectsIn, limit: int) -> tuple[list[Question], int]:
        self._inside(projects)
        return self._f.questions.waiting_of(self.membership.agent.id, projects, limit)

    def answered(self, projects: ProjectsIn, limit: int, read_at: Mapping[int, datetime]) -> tuple[list[Question], int]:
        """The answers of the last 7 days, or since the agent last read their project (`read_at`) if longer ago."""
        self._inside(projects)
        return self._f.questions.answered_to(self.membership.agent.id, projects, limit, read_at)

    def mentions_of_me(
        self, projects: ProjectsIn, limit: int, read_at: Mapping[int, datetime]
    ) -> tuple[list[tuple[TaskEvent, str]], int]:
        """The comments on member tasks and pages that mention the agent, of the last 7 days or since it last read
        their project (`read_at`) if longer ago, the newest first, and how many."""
        self._inside(projects)
        return self._f.comments.mentioning(self.membership.agent.id, projects, limit, read_at)

    def wake(self, marks: Mapping[int, tuple[int, str]]) -> list[str]:
        """The reasons of `has_work` found in the history above the marks {member project: (event id, role)}."""
        self._inside(self.rights.within(frozenset(marks)))
        rows = [(p, event_id, role) for p, (event_id, role) in sorted(marks.items())]
        rights = self.rights
        return self._f.team.wake_reasons(self.membership.agent.id, rows, rights.hidden, rights.named)

    def actionable(self, projects: ProjectsIn) -> int:
        """How many tasks of `projects` the agent can act on (TeamRepository.actionable_counts)."""
        self._inside(projects)
        me = self.membership.agent.id
        return self._f.team.actionable_counts([(me, p) for p in sorted(projects.ids)]).get(me, 0)

    def _led(self, projects: ProjectsIn) -> ProjectsIn:
        """Those of `projects` it is the PM of."""
        return ProjectsIn(frozenset(p for p in projects.ids if self.membership.is_pm(p)), projects.hidden)

    def questions_waiting_for_me(self, projects: ProjectsIn) -> int:
        """How many questions wait for the agent as the PM of the tasks of `projects`."""
        self._inside(projects)
        mine = self._led(projects)
        return self._f.questions.count_for_pm(self.membership.agent.id, mine) if mine.ids else 0

    def questions_for_me(self, projects: ProjectsIn, limit: int) -> tuple[list[Question], int]:
        """The questions about the tasks of `projects` that wait for this agent as the PM of their project, the
        oldest first."""
        self._inside(projects)
        mine = self._led(projects)
        if not mine.ids:
            return [], 0
        return self._f.questions.for_pm(self.membership.agent.id, mine, limit)

    def proposal(self, proposal_id: int) -> tuple[Proposal, Shown, list[Proposal]]:
        """A proposal of a member project, already checked by the input guard."""
        found = self._f.proposals.show(proposal_id)
        if found[0].project_id not in self.membership.projects:
            raise not_found("Proposal", proposal_id)
        return found

    def proposals_of_mine(self, projects: ProjectsIn, read_at: Mapping[int, datetime]) -> list[Proposal]:
        """The agent's own proposals that wait or were decided lately, in those of `projects` where it is the PM."""
        self._inside(projects)
        mine = self._led(projects)
        return self._f.proposals.of_proposer(self.membership.agent.id, mine, read_at) if mine.ids else []

    def teammates(self, project_id: int) -> list[Actor]:
        """The teammates of a member project that may work, in the order they joined."""
        found = [a for a in self.team_of(project_id) if a.projects.get(project_id) == Role.TEAMMATE.value]
        return sorted((a for a in found if a.disabled_at is None), key=lambda a: a.id)

    def last_decided(self, project_id: int) -> int:
        """The number of the last decision on a proposal of this agent in a project."""
        return self._f.proposals.last_decided(project_id, self.membership.agent.id)

    def waits_person(self, project_id: int) -> int:
        """How many proposals of a project wait for a person."""
        self._inside(self.rights.within(frozenset({project_id})))
        return self._f.proposals.waiting_for_people().get(project_id, 0)

    def waits_to_end(self, project_id: int) -> set[int]:
        """The tasks of a project whose end, or going to the trash, waits to be agreed."""
        self._inside(self.rights.within(frozenset({project_id})))
        acts = (t for p in self._f.proposals.waiting(project_id) if p.basis is not None for t in p.basis.acts)
        return {i for touch in acts if touch.what in ("status", "trash") for i in touch.tasks}

    def mergeable(self, project_id: int) -> list[Merge]:
        self._inside(self.rights.within(frozenset({project_id})))
        return self._f.proposals.mergeable(project_id)

    def unreported(self, project_id: int) -> list[int]:
        self._inside(self.rights.within(frozenset({project_id})))
        return self._f.work.unreported(project_id)

    def named_in_brief(self, project_id: int, text: str) -> list[tuple[Task, bool]]:
        """The active tasks of a member project its Brief names as #12, each with whether only people wrote its text.
        Any other number is left out without a word: it would tell of another project."""
        found = [t for t in self.tasks(mentioned_ids(text)) if t.project_id == project_id]
        writers = self._f.queries.text_writers(t.stored_id for t in found)
        return [(t, not writers.get(t.stored_id, (False, False))[1]) for t in found]

    def escalates_at(self, question: Question) -> datetime:
        return self._f.questions.escalates_at(question)

    def question_for_me(self, question_id: int) -> Question:
        """A question this agent may answer or pass on, checked before anything else: sent to it, about an
        active task of a member project where it is the PM now; any other is not found, as one that never was.
        Then refused if it was answered, or if it no longer waits for this agent."""
        me = self.membership.agent.id
        where = self.lookup.questions([question_id]).get(question_id)
        if where is None or where[1] != me or not self.membership.is_pm(where[0]):
            raise not_found("Question", question_id)
        question = self._f.questions.get(question_id)
        if question.answer is not None:
            raise ToolError(ALREADY_ANSWERED.format(id=question_id))
        if not self._f.questions.waits_for_pm(question_id, me):
            raise ToolError(NOW_OWNERS.format(id=question_id))
        return question

    def recent(self, hours: int, projects: ProjectsIn, limit: int) -> list[tuple[TaskEvent, str]]:
        """The newest events of the active tasks of `projects`, redacted, each with its task's title."""
        self._inside(projects)
        found = self._f.queries.recent_activity(limit, timedelta(hours=hours), projects)
        events = self._redact.events([e for e, _ in found])
        return [(e, title) for e, (_, title) in zip(events, found, strict=True)]
