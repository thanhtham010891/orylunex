"""The only code that turns a thing outside the agent's projects into a marker: in the history,
a task, project or status the agent does not reach becomes {"outside": true}. Every
event type of history/models.py (EVENT_TYPES) is handled here; a test covers each."""

from dataclasses import replace
from typing import Any

from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.membership import Membership
from orylunex.history.models import TaskEvent

OUTSIDE: dict[str, Any] = {"outside": True}

# Event types whose `changes` hold nothing of another project: kept as they are.
PLAIN_EVENTS = frozenset({"created", "restored", "attachment_added", "attachment_deleted", "commented"})
# Event types of history/models.py that name a question by an id no tool takes (it is left out).
QUESTION_EVENTS = frozenset({"asked", "answered"})
LINK_EVENTS = frozenset({"dependency_added", "dependency_removed"})
# Event types only pages have, whose history no tool reads.
PAGE_EVENTS = frozenset({"moved", "confirmed", "confirmation_removed"})


class Redactor:
    def __init__(self, membership: Membership, lookup: Lookup):
        self._m = membership
        self._lookup = lookup

    def events(self, events: list[TaskEvent]) -> list[TaskEvent]:
        """`events` as an agent may read them. The tasks and statuses they name are looked up in one query each."""
        task_ids = [e.changes["task"]["id"] for e in events if e.type in LINK_EVENTS and "task" in e.changes]
        status_ids = [
            ref["id"]
            for e in events
            if e.type == "updated" and isinstance(e.changes.get("status_name"), dict)
            for ref in e.changes["status_name"].values()
            if isinstance(ref, dict) and "id" in ref
        ]
        tasks = self._lookup.any_tasks(task_ids) if task_ids else {}
        statuses = self._lookup.statuses(status_ids) if status_ids else {}
        return [replace(e, changes=self._changes(e, tasks, statuses)) for e in events]

    def _project(self, ref: Any) -> Any:
        """A project named by the history: by its code and the name it had, if the agent is a member; Home stays
        None."""
        if ref is None:
            return None
        project_id = ref.get("id") if isinstance(ref, dict) else None
        if project_id is None or self._m.role(project_id) is None:
            return OUTSIDE
        return {"code": self._m.code_of(project_id), "name": ref.get("name")}

    def _changes(self, event: TaskEvent, tasks: dict[int, int | None], statuses: dict[int, int]) -> dict[str, Any]:
        changes = event.changes
        if event.type in PLAIN_EVENTS:
            return changes
        if event.type in QUESTION_EVENTS:
            return {k: v for k, v in changes.items() if k != "question_id"}
        if event.type in LINK_EVENTS:
            ref = changes.get("task") or {}
            inside = self._m.role(tasks.get(ref.get("id", 0))) is not None
            return {**changes, "task": {"id": ref["id"], "title": ref.get("title")} if inside else OUTSIDE}
        if event.type == "trashed":
            return {**changes, "project": self._project(changes["project"])} if "project" in changes else changes
        if event.type == "updated":
            shown = dict(changes)
            if "project" in shown:
                shown["project"] = {side: self._project(ref) for side, ref in shown["project"].items()}
            if "status_name" in shown:
                shown["status_name"] = {side: self._status(ref, statuses) for side, ref in shown["status_name"].items()}
            return shown
        # An event of a page, or of a type nobody classified: nothing of it is shown (and the output check would refuse
        # it).
        return {}

    def _status(self, ref: Any, statuses: dict[int, int]) -> Any:
        """A status named by the history: its name, if it is a status of a member project; never its id."""
        if ref is None:
            return None
        if self._m.role(statuses.get(ref.get("id", 0))) is None:
            return OUTSIDE
        return {"name": ref.get("name")}
