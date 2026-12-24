"""`has_work`: whether an agent has work, asked without reading it. Reasons and counts only, over its member
projects that are not paused, where it is not a viewer: nothing that names a task, a project, an actor or a text. It
writes nothing; only `my_work` moves the marks."""

from datetime import timedelta
from typing import Any

from orylunex.actors.models import Role
from orylunex.assistant.access.binding import Access
from orylunex.assistant.reads import brief_hash
from orylunex.assistant.toolbox import Tool
from orylunex.core.http import StrictBody
from orylunex.tasks.models import ProjectsIn

DUE_AFTER = timedelta(minutes=60)
"""How long after its last `my_work` in a project the PM of that project is woken to look at it again."""

REASONS = (
    "joined",
    "assigned",
    "answered",
    "commented",
    "mentioned",
    "unassigned",
    "question",
    "brief",
    "project",
    "due",
)
"""Every reason, in the order an answer gives them."""

SHOWN_BY = {
    "joined": "a project you are new in, or where your role changed: read its Brief (`get_brief`).",
    "assigned": "a task assigned to you, or moved into your project while yours: `my_work.tasks`.",
    "answered": "an answer to a question you asked: `my_work.answered`.",
    "commented": "a comment by someone else on a task of yours: `my_work.comments_on_yours`.",
    "mentioned": "a comment that called you: `my_work.mentioned_you`.",
    "unassigned": "a task left without an assignee where you are a developer: `find_tasks` with assignee `none`.",
    "question": "a question your team asked you, as their PM: `my_work.questions_for_you`.",
    "brief": "the Brief of a project you are the PM of changed: `get_brief`.",
    "project": "something changed in a project you are the PM of: `team_status`, `project_health`, `recent_activity`.",
    "due": "you have not looked at a project you are the PM of for an hour: `project_health`.",
}
"""What each reason means, and where the cycle finds it."""

FOR_ROLE = {"unassigned": "developer", "question": "pm", "brief": "pm", "project": "pm", "due": "pm"}
"""The reasons of one role only; the others are for every role."""


class HasWorkInput(StrictBody):
    pass


def active_projects(access: Access) -> dict[int, str]:
    """{project id: role} of the member projects that are not paused, where the agent is not a viewer."""
    membership = access.membership
    return {p: r for p, r in membership.roles.items() if p not in membership.paused and r != Role.VIEWER.value}


class Wake:
    def __init__(self, access: Access):
        self._a = access

    def has_work(self, _data: HasWorkInput) -> dict[str, Any]:
        active = active_projects(self._a)
        if not active:
            return {"work": False}
        view, seen = self._a.view, self._a.seen
        marks = seen.of(self._a.membership.agent.id)
        now = seen.clock()
        found: set[str] = set()
        known: dict[int, tuple[int, str]] = {}
        for project_id, role in active.items():
            mark = marks.get(project_id)
            if mark is None or mark.role != role:
                found.add("joined")  # its history before is not new: the Brief and `my_work` tell the rest
            if mark is not None:
                known[project_id] = (mark.event_id, role)
        found.update(view.wake(known) if known else [])
        managed = [p for p in known if active[p] == Role.PM.value]
        if managed:
            briefs = {p.id: p.description for p in view.projects() if p.id in managed}
            if any(brief_hash(briefs.get(p, "")) != marks[p].brief_hash for p in managed):
                found.add("brief")
            if any(now - marks[p].seen_at > DUE_AFTER for p in managed):
                found.add("due")
        projects = ProjectsIn(frozenset(active))
        actionable = view.actionable(projects)
        is_pm = any(r == Role.PM.value for r in active.values())
        waiting = view.questions_waiting_for_me(projects) if is_pm else 0
        new = [r for r in REASONS if r in found]
        if not new and not actionable and not waiting:
            return {"work": False}
        answer: dict[str, Any] = {"work": True, "new": new, "actionable": actionable}
        if is_pm:
            answer["questions_waiting"] = waiting
        return answer

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "has_work",
                "Whether you have work now, without reading it: `work`, and when true the reasons since your last"
                " `my_work` (`new`), how many tasks you can act on (`actionable`) and, as a PM, how many questions wait"
                " for you (`questions_waiting`). It changes nothing; call `my_work` to see what the work is.",
                HasWorkInput,
                self.has_work,
            )
        ]
