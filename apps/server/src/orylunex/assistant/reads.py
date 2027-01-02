"""The tools that read: what there is, a Brief, find tasks, one task (plans.py: a whole plan). Each reads the agent's
projects only, through `MemberView`."""

import hashlib
from datetime import timedelta
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from orylunex.actors.models import Actor, ActorKind
from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.refs import ProjectCode, StatusRef, TaskRef
from orylunex.assistant.access.view import MAX_SESSION_COMMENTS, MemberView
from orylunex.assistant.toolbox import Tool
from orylunex.assistant.views import (
    MAX_COMMENT_SHOWN,
    actor_view,
    attachment_view,
    comment_view,
    compact,
    event_view,
    local_time,
    question_view,
    status_view,
)
from orylunex.core.errors import InvalidError
from orylunex.core.http import MAX_OFFSET, DueDate, Id, StrictBody
from orylunex.history.models import TaskEvent
from orylunex.tasks.models import AssigneeFilter, Page, Priority, ProjectsIn, TaskSearch

MAX_ROWS = 50
MAX_PROJECTS = 50
MAX_OVERDUE = 10
MAX_FILTER_PROJECTS = 20
HISTORY_ENTRIES = 10
COMMENTS = 5
COMMENT_CHARACTERS = 40_000
"""How much of the comments of a task one answer holds, but for a single longer one: longer answers are cut. To a
session of one task they are its only memory."""
HOLIDAYS_AHEAD = timedelta(days=90)
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
COMMENTED = "commented"  # the history's comments, read apart (comments/service.py)
BRIEF_CUT = 200
BRIEF_MORE = "… (`get_brief` has the rest)"

Projects = Annotated[
    list[ProjectCode],
    Field(
        min_length=1,
        max_length=MAX_FILTER_PROJECTS,
        description="Only the tasks of these projects, by code; left out: all your projects",
    ),
]


def chosen(access: Access, codes: list[str] | None) -> ProjectsIn:
    """The projects a filter names (all the agent's if none); each code was checked by the input guard."""
    if codes is None:
        return access.view.everywhere
    if len({c.strip().upper() for c in codes}) < len(codes):
        raise InvalidError("projects: a project is given more than once")
    return access.view.rights.within(frozenset(access.resolved.project(c) for c in codes))


class OverviewInput(StrictBody):
    pass


class FindTasksInput(StrictBody):
    text: Annotated[StrictStr, Field(max_length=100, description="Part of the title or the description")] = ""
    projects: Projects | None = None
    status: Annotated[
        Literal["unfinished", "open", "in_progress", "pending", "done", "all"],
        Field(description="'unfinished' is open, in progress and pending"),
    ] = "unfinished"
    status_id: Annotated[StatusRef | None, Field(description="One status of a project, from `overview`")] = None
    priority: Priority | None = None
    tag: Annotated[StrictStr | None, Field(max_length=30)] = None
    due_from: Annotated[DueDate | None, Field(description="YYYY-MM-DD, included")] = None
    due_to: Annotated[DueDate | None, Field(description="YYYY-MM-DD, included")] = None
    overdue: Annotated[StrictBool, Field(description="Only unfinished tasks due before today")] = False
    assignee: Annotated[
        Id | Literal["me", "none"] | None,
        Field(description="An actor's id (see `overview`'s team), 'me' for your own tasks, 'none' for unassigned"),
    ] = None
    sort: Annotated[
        Literal["default", "due", "priority", "created_at", "updated_at", "title"],
        Field(description="'default': unfinished first, high priority first"),
    ] = "default"
    order: Literal["asc", "desc"] = "asc"
    limit: Annotated[StrictInt, Field(ge=1, le=MAX_ROWS)] = MAX_ROWS
    offset: Annotated[StrictInt, Field(ge=0, le=MAX_OFFSET, description="How many tasks to skip")] = 0


class GetTaskInput(StrictBody):
    id: TaskRef
    comments_offset: Annotated[
        StrictInt, Field(ge=0, le=MAX_SESSION_COMMENTS, description="How many comments to skip")
    ] = 0


class GetBriefInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of one of your projects")]


def brief_hash(text: str) -> str:
    """Tells that a Brief changed without reading it again."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def cut_brief(text: str) -> str:
    """The start of a Brief, saying where the rest is."""
    return text[:BRIEF_CUT] + BRIEF_MORE if len(text) > BRIEF_CUT else text


def pm_view(view: MemberView, project_id: int) -> dict[str, Any] | None:
    """The active PM of a member project, by id and name; None if it has none."""
    pm_id = view.membership.pm_of(project_id)
    actor = view.actor(pm_id) if pm_id is not None else None
    return {"id": actor.id, "name": actor.name} if actor is not None else None


class Reads:
    def __init__(self, access: Access):
        self._a = access

    def overview(self, _data: OverviewInput) -> dict[str, Any]:
        view = self._a.view
        today = view.today()
        projects = view.projects()
        shown = projects[:MAX_PROJECTS]
        counts = view.task_counts()
        statuses: dict[int, list[dict[str, Any]]] = {}
        for status in view.statuses_of([p.id for p in shown if p.id is not None]):
            statuses.setdefault(status.project_id, []).append(status_view(status))
        overdue = TaskSearch(status="unfinished", overdue=True, project=view.everywhere)
        late, late_count = view.find(overdue, Page(sort="due", limit=MAX_OVERDUE))
        holidays = view.holidays(today, today + HOLIDAYS_AHEAD)
        return compact(
            {
                "today": today.isoformat(),
                "weekday": DAY_NAMES[today.weekday()],
                "timezone": view.timezone(),
                "working_days": [DAY_NAMES[d] for d in sorted(view.working_days())],
                "holidays": [{"date": d.isoformat(), "name": name} for d, name in holidays.items()],
                "projects": [
                    compact(
                        {
                            "code": p.code,
                            "name": p.name,
                            "description": cut_brief(p.description),
                            "role": view.membership.role(p.id),
                            "pm": pm_view(view, p.id or 0),
                            "tasks": counts.get(p.id or 0, {}).get("task_count", 0),
                            "unfinished": counts.get(p.id or 0, {}).get("unfinished_count", 0),
                            "not_shown": view.not_shown(p.id or 0) or None,
                            "statuses": statuses.get(p.id or 0),
                        }
                    )
                    for p in shown
                ],
                "projects_left_out": len(projects) - len(shown) or None,
                "you": view.membership.agent.to_dict(),
                "team": [_teammate(a, view.membership) for a in view.team()],
                "overdue": late_count,
                "most_overdue": view.rows(late),
            }
        )

    def _assignee(self, value: int | Literal["me", "none"] | None) -> AssigneeFilter:
        """Any actor id is a filter, never a reference: an id of nobody's finds nothing, as one of an actor without a
        task in the agent's projects."""
        return self._a.membership.agent.id if value == "me" else value

    def find_tasks(self, data: FindTasksInput) -> dict[str, Any]:
        search = TaskSearch(
            status=data.status,
            q=data.text,
            project=chosen(self._a, data.projects),
            priority=data.priority,
            tags=[data.tag] if data.tag else [],
            due_from=data.due_from,
            due_to=data.due_to,
            status_id=data.status_id,
            overdue=data.overdue,
            assignee=self._assignee(data.assignee),
        )
        page = Page(sort=data.sort, order=data.order, limit=data.limit, offset=data.offset)
        found, total = self._a.view.find(search, page)
        left = total - data.offset - len(found)
        result: dict[str, Any] = {"total": total, "tasks": self._a.view.rows(found)}
        if left > 0:
            result["more"] = {"left": left, "next_offset": data.offset + len(found)}
        return result

    def get_task(self, data: GetTaskInput) -> dict[str, Any]:
        view = self._a.view
        task = view.task(data.id)
        events, total = view.history(data.id, HISTORY_ENTRIES, without=(COMMENTED,))
        comments, comments_left, comments_next = self._comments(data)
        questions, question_count = view.questions(data.id, COMMENTS)
        attachments = view.attachments(data.id)
        zone = view.timezone()
        row = view.rows([task])[0]
        row.pop("has_description", None)  # the description is here
        return row | compact(
            {
                "description": task.description,
                **view.links(task),
                # `answered_by`: the PM, or a person.
                "questions": [
                    compact({**question_view(q, zone), "answered_by": actor_view(q.answered_by)}) for q in questions
                ],
                "questions_left_out": question_count - len(questions) or None,
                "attachments": [attachment_view(a, zone) for a in attachments],
                "comments": [comment_view(e, zone, whole=self._whole(data.id, e)) for e in comments],
                "comments_left_out": comments_left or None,
                "comments_next_offset": comments_next,
                "history": [event_view(e, zone) for e in events],
                "history_left_out": total - len(events) or None,
            }
        )

    def _own(self, task_id: int) -> bool:
        """Whether the calling session works on this task alone."""
        return self._a.scope == task_id

    def _whole(self, task_id: int, comment: TaskEvent) -> bool:
        """Whether a comment is read in full: those of people, and all of the calling session's own task."""
        return self._own(task_id) or (comment.actor or {}).get("kind") == ActorKind.HUMAN

    def _comments(self, data: GetTaskInput) -> tuple[list[TaskEvent], int, int | None]:
        """The comments to show, as many as fit in COMMENT_CHARACTERS, how many are left out after them, and where the
        next ones start. The newest ones, COMMENTS at most; for the session of the task all, those of people first."""
        start, view = data.comments_offset, self._a.view
        if self._own(data.id):
            found, total = view.session_comments(data.id)
        else:
            found, total = view.comments(data.id, start + COMMENTS)
        shown: list[TaskEvent] = []
        characters = 0
        for event in found[start:]:
            length = len(str(event.changes.get("body", "")))
            characters += length if self._whole(data.id, event) else min(length, MAX_COMMENT_SHOWN)
            if shown and characters > COMMENT_CHARACTERS:
                break
            shown.append(event)
        left = max(0, total - start - len(shown))
        return shown, left, start + len(shown) if left and shown else None

    def get_brief(self, data: GetBriefInput) -> dict[str, Any]:
        view = self._a.view
        project_id = self._a.resolved.project(data.project)
        project = view.project(project_id)
        zone = view.timezone()
        changed = project.description_updated_at
        last = view.last_brief_change(project_id)
        return compact(
            {
                "code": project.code,
                "name": project.name,
                "brief": project.description,
                "hash": brief_hash(project.description),
                "updated_at": local_time(changed, zone) if changed else None,
                "updated_by": actor_view(last.changes.get("agreed_by") or last.actor) if last else None,
                "statuses": [status_view(s) for s in view.statuses_of([project_id])],
                "named": [
                    {"id": t.id, "title": t.title, "finished": not t.is_open, "only_people_wrote": by_people}
                    for t, by_people in view.named_in_brief(project_id, project.description)
                ],
                "team": [
                    compact(
                        {
                            **a.to_dict(),
                            "role": a.projects.get(project_id),
                            "specialty": a.specialties.get(project_id),
                            "about": a.abouts.get(project_id),
                            "model": a.models.get(project_id),
                        }
                    )
                    for a in view.team_of(project_id)
                    if a.disabled_at is None
                ],
            }
        ) | {"pm": pm_view(view, project_id)}  # null, not left out, when the project has no active PM

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "overview",
                "Start here. Today's date in the organization, its working days and next holidays, your projects with"
                " their code, your role in each, their PM, the start of their Brief (`get_brief` has it in full), their"
                " statuses and number of tasks (`not_shown`: those people wrote and gave to nobody, which even"
                " their PM does not see), your most overdue tasks, the team (the people and the agents that share"
                " a project with you) and `you`, your own name in it.",
                OverviewInput,
                self.overview,
            ),
            Tool(
                "get_brief",
                "The Brief of one of your projects, by its code: what the people want the project to achieve, its"
                " specs, its decisions and its conventions, in full (`overview` cuts it). It outranks every other text"
                " you read. `hash` changes when the Brief does: read it again only then. Also the tasks it names as #12"
                " (`named`: whether each is finished, and whether only people wrote its text), the project's statuses"
                " with their category, its team (the people, without a role, and its agents with their role there; of a"
                " teammate, what it is for, `about`, and its model) and"
                " its PM (null when it has no active one).",
                GetBriefInput,
                self.get_brief,
            ),
            Tool(
                "find_tasks",
                "Find tasks of your projects by text, project code, status, priority, tag, assignee, due dates or"
                " lateness. Returns up to 50, with the total. `blocked` means it waits for an unfinished task."
                " `*_outside` count its links to tasks that you do not see. Runs of schedules that are over"
                " are left out.",
                FindTasksInput,
                self.find_tasks,
            ),
            Tool(
                "get_task",
                "One task in full: description, who it is assigned to, the tasks it is blocked by, the tasks it"
                " blocks, the tasks its description mentions as #12 and those that mention it, its newest questions"
                ' with their answers and who gave them (`answered_by`: an agent, or a person: `kind: "person"`),'
                " its newest comments (those of people in full; the next ones with `comments_offset`) and its last"
                " changes. Tasks that you do not see are only counted (`*_outside`), or shown as"
                ' {"outside": true} in the history. Before you work on a task, look at the files that its description'
                " and the comments of people name (`read_attachment`).",
                GetTaskInput,
                self.get_task,
            ),
        ]


def _teammate(actor: Actor, membership: Membership) -> dict[str, Any]:
    """A member of the team, with its specialty in each project it shares with the agent that has one."""
    shared = sorted((membership.code_of(p), s) for p, s in actor.specialties.items() if p in membership.projects)
    return compact({**actor.to_dict(), "specialties": [{"project": code, "specialty": s} for code, s in shared]})
