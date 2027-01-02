"""Read-only views of the active tasks: the lists, their counts and the statistics. Filtering, sorting, paging and
the statistics run in SQL (TaskRepository). Writes go through TaskService (tasks/service.py); this module never
imports it."""

from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any

from orylunex.core.acting import current
from orylunex.core.clock import OrgTime
from orylunex.core.errors import InvalidError
from orylunex.core.text import search_key
from orylunex.core.trash import Retention
from orylunex.history.models import MAX_HISTORY_PAGE, TaskEvent
from orylunex.history.repository import EventRepository
from orylunex.tasks.lookup import active_task
from orylunex.tasks.models import (
    ANY_PROJECT,
    SORT_KEYS,
    Page,
    Priority,
    ProjectFilter,
    ProjectsIn,
    Task,
    TaskFilter,
    TaskSearch,
    TaskStatus,
    TaskType,
)
from orylunex.tasks.numbers import NumberRepository
from orylunex.tasks.repository import TaskRepository

# Tags offered while typing one: the most used, so the list stays short in a large org.
MAX_TAG_SUGGESTIONS = 200
EVERY_TASK = TaskSearch()
WHOLE_LIST = Page()
ME = "me"  # in a search, `@me`: the signed-in person, whatever their name


class TaskQueries:
    """Read-only views over the active tasks. The tasks it returns are for serializing, never for changing."""

    def __init__(
        self,
        tasks: TaskRepository,
        numbers: NumberRepository,
        events: EventRepository,
        *,
        org_time: OrgTime,
        trash_retention_days: Callable[[], int],
    ):
        self._tasks = tasks
        self._numbers = numbers
        self._events = events
        self._org_time = org_time
        self._trash = Retention(trash_retention_days, org_time.clock)
        self._clock = org_time.clock

    def today(self) -> date:
        """The org's date: what `overdue` and the statistics count from."""
        return self._org_time.today()

    def many(self, task_ids: Iterable[int]) -> list[Task]:
        """The active tasks among `task_ids`, in id order."""
        return self._tasks.many(task_ids)

    def project_ids(self, task_ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: project id (None: Home)} of those of `task_ids` that exist, in the trash too: where a task named
        by a history event is, which says whether a reader kept to one project may see it."""
        return self._tasks.project_ids(task_ids)

    def active_project_ids(self, task_ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: project id (None: Home)} of the active tasks among `task_ids`."""
        return self._tasks.active_project_ids(task_ids)

    def get(self, task_id: int) -> Task:
        """An active task. Tasks in the trash are treated as not found."""
        return active_task(self._tasks, task_id)

    @property
    def tasks(self) -> list[Task]:
        """Active tasks (not in the trash), in id order."""
        return self._tasks.list()

    def _filter(self, search: TaskSearch) -> TaskFilter:
        if search.due_from is not None and search.due_to is not None and search.due_from > search.due_to:
            raise InvalidError("due_from must be on or before due_to")
        assignee = search.assignee
        now = current()
        if isinstance(assignee, str) and assignee.lower() == ME and now is not None and now.actor is not None:
            assignee = int(now.actor["id"])
        return TaskFilter(
            status=None if search.status in ("all", "unfinished") else TaskStatus(search.status),
            unfinished=search.status == "unfinished",
            keyword=search_key(search.q.strip()),
            types=tuple(sorted({TaskType(t) for t in search.types}, key=lambda t: t.value)),
            schedule_id=search.schedule_id,
            project=search.project,
            priority=Priority(search.priority) if search.priority is not None else None,
            tags=tuple(dict.fromkeys(search_key(t.strip()) for t in search.tags if t and t.strip())),
            due_from=search.due_from,
            due_to=search.due_to,
            status_id=search.status_id,
            overdue_on=self.today() if search.overdue else None,
            assignee_id=assignee if isinstance(assignee, int) else None,
            assignee_name=assignee if isinstance(assignee, str) and assignee.lower() != "none" else None,
            unassigned=isinstance(assignee, str) and assignee.lower() == "none",
        )

    def query(self, search: TaskSearch = EVERY_TASK, page: Page = WHOLE_LIST) -> list[Task]:
        """The active tasks `search` asks for, sorted and cut as `page` says."""
        if page.sort not in SORT_KEYS or page.order not in ("asc", "desc"):
            raise InvalidError("Unknown sort or order")
        if page.sort == "manual" and not (search.project is None or isinstance(search.project, int)):
            raise InvalidError("The manual order needs a project: each project has its own")
        if (page.limit is not None and page.limit < 1) or page.offset < 0:
            raise InvalidError("limit must be at least 1 and offset at least 0")
        return self._tasks.query(self._filter(search), page.sort, page.order, page.limit, page.offset)

    def count(self, search: TaskSearch = EVERY_TASK) -> int:
        """How many tasks `query` finds with the same search, all pages together."""
        return self._tasks.count(self._filter(search))

    def tags(self) -> list[tuple[str, int]]:
        """Each tag of the tasks outside the trash with how many have it, most used first (at most
        MAX_TAG_SUGGESTIONS), counted in SQL."""
        return self._tasks.tag_counts(MAX_TAG_SUGGESTIONS)

    def stats(self, today: date | None = None, project: ProjectFilter = ANY_PROJECT) -> dict[str, Any]:
        """Counts of the active tasks of `project` (closed runs included), computed in SQL."""
        found = self._tasks.stats(project, today)
        counts = {s.value: found["per_status"].get(s.value, 0) for s in TaskStatus}
        total = sum(counts.values())
        # Skipped runs were never due work, so they do not count toward the completion rate.
        counted = total - counts["skipped"]
        percent = round(counts["done"] * 100 / counted) if counted else 0
        result = {"total": total, **counts, "percent_done": percent}
        if "by_status" in found:  # a project: also per status of the project
            result["by_status"] = found["by_status"]
        if "overdue" in found:
            result["overdue"] = found["overdue"]
        return result

    def times_back(self, task_id: int) -> int:
        """How often a task was given back as it just was, by the same one to the same one."""
        return self._events.times_back(task_id)

    def text_writers(self, task_ids: Iterable[int]) -> dict[int, tuple[bool, bool]]:
        """{task id: (whether an agent wrote its description last, whether one ever did)}."""
        return self._events.text_writers(list(task_ids))

    def history(
        self,
        task_id: int,
        limit: int = 50,
        offset: int = 0,
        only: tuple[str, ...] = (),
        without: tuple[str, ...] = (),
        story: bool = False,
    ) -> tuple[list[TaskEvent], int]:
        """Activity of an active task or page, newest first, and the total number of events; `only` keeps the events of
        those types, `without` leaves them out (e.g. the comments, read apart), `story` leaves out the edits that are
        no change of status or of assignee."""
        if not 1 <= limit <= MAX_HISTORY_PAGE or offset < 0:
            raise InvalidError(f"limit must be 1..{MAX_HISTORY_PAGE} and offset >= 0")
        self._numbers.active(task_id)
        return (
            self._events.list(task_id, limit, offset, only=only, without=without, story=story),
            self._events.count(task_id, only=only, without=without, story=story),
        )

    def recent_activity(
        self, limit: int, within: timedelta, projects: ProjectsIn | None = None
    ) -> list[tuple[TaskEvent, str]]:
        """The newest events of every task in the last `within`, each with its task's title; with `projects`, of the
        active tasks of those projects only."""
        ids, hidden = (None, frozenset[int]()) if projects is None else (projects.ids, projects.hidden)
        return self._events.recent(limit, self._clock() - within, ids, hidden)

    # ---------------- trash ----------------

    def trash(self, limit: int | None = None, offset: int = 0) -> list[Task]:
        """Tasks in the trash, most recently deleted first (runs are listed with their schedule), optionally one
        page. Expired ones are left out even before the scheduler purges them."""
        return self._tasks.trash(self._trash.since(), limit, offset)

    def trash_count(self) -> int:
        return self._tasks.trash_count(self._trash.since())

    def purge_at(self, task: Task) -> datetime | None:
        """When a task in the trash is deleted for good, with the org's current retention."""
        return self._trash.purge_at(task.deleted_at)
