"""What an agent may do with a task, which depends on whose it is (tasks/whose.py). One rule, asked by every barrier:
what the input names (refs.py), what is written (writes_view.py), what is read (view.py) and what leaves (egress.py)."""

from enum import IntEnum
from functools import cached_property

from orylunex.actors.models import ActorKind
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.features import Features
from orylunex.core.text import mentioned_ids
from orylunex.tasks.models import ProjectsIn, Task


class Right(IntEnum):
    """Each allows what those before it do."""

    NONE = 0  # the task is as one that does not exist
    READ = 1
    TALK = 2  # comment, and attach files
    TAKE = 3  # a person's task that nobody has, where the PM was called: take it, or give it to a teammate
    WORK = 4


class Rights:
    """For one call: what it reads is kept until the call is over."""

    def __init__(self, features: Features, membership: Membership, *, everything: bool = False, own: int | None = None):
        """`everything`: a runner asks, which has to know of every task of the project. `own`: the task of the calling
        session, which it reads to its end, whoever took it meanwhile."""
        self._f = features
        self._m = membership
        self._everything = everything
        self._own = own
        self._agents: dict[int, bool] = {}

    def as_agent(self) -> "Rights":
        """Those of the agent itself, where a runner asks."""
        return Rights(self._f, self._m, own=self._own) if self._everything else self

    @property
    def _led(self) -> frozenset[int]:
        """The projects it is the PM of."""
        return frozenset(p for p in self._m.projects if self._m.is_pm(p))

    @cached_property
    def _named(self) -> dict[int, frozenset[int]]:
        projects = self._f.projects.many(self._m.projects)
        return {p.id or 0: frozenset(mentioned_ids(p.description)) for p in projects}

    @cached_property
    def named(self) -> frozenset[int]:
        """The tasks of its projects that the Brief of their own project names."""
        ids = frozenset().union(*self._named.values())
        where = self._f.queries.project_ids(ids) if ids else {}
        return frozenset(i for i, project in where.items() if i in self._named.get(project or 0, ()))

    @cached_property
    def _put_aside(self) -> dict[int, tuple[int, bool]]:
        """The unfinished tasks people gave to nobody, but those it was called on and those the Brief names."""
        if self._everything:
            return {}
        found = self._f.whose.put_aside(self._m.projects)
        if not found:
            return {}
        led = self._led
        called = self._f.whose.called(self._m.agent.id, [i for i, (project, _) in found.items() if project in led])
        return {
            i: (project, trashed)
            for i, (project, trashed) in found.items()
            if i != self._own and i not in called and i not in self._named.get(project, ())
        }

    @cached_property
    def hidden(self) -> frozenset[int]:
        """The tasks of its projects it may not know of, in the trash too."""
        return frozenset(self._put_aside)

    def not_shown(self, project_id: int) -> int:
        """How many active tasks of a project are hidden from it."""
        return sum(project == project_id and not trashed for project, trashed in self._put_aside.values())

    def within(self, projects: frozenset[int]) -> ProjectsIn:
        """The tasks of `projects` it may know of: what every list and count is limited to."""
        return ProjectsIn(projects, self.hidden)

    def _has_agent(self, actor_id: int) -> bool:
        if actor_id not in self._agents:
            actor = self._f.actors.get(actor_id)
            self._agents[actor_id] = actor is not None and actor.kind == ActorKind.AGENT
        return self._agents[actor_id]

    def of(self, task: Task) -> Right:
        """What it may do with a task of its projects. A teammate is held to the task of its session besides
        (MemberWrites)."""
        task_id, led = task.stored_id, self._m.is_pm(task.project_id)
        if task.assignee_id is not None and self._has_agent(task.assignee_id):
            return Right.WORK
        if task.assignee_id is None and self._f.whose.left_by_agents(task_id):
            return Right.WORK if led else Right.READ
        if task_id in self.hidden:
            return Right.NONE
        if not led or not self._f.whose.called(self._m.agent.id, [task_id]):
            return Right.READ
        return Right.TAKE if task.assignee_id is None and task.is_open else Right.TALK
