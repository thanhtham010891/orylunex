"""The tools of an agent working in a team: its own work, what the others did, taking a task, commenting on one and
asking the people."""

from datetime import datetime
from typing import Annotated, Any

from pydantic import Field, StrictBool, StrictInt, StrictStr, model_validator

from orylunex.actors.models import Role
from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ProjectCode, QuestionRef, TaskRef
from orylunex.assistant.errors import EITHER_ANSWER
from orylunex.assistant.inputs import Version
from orylunex.assistant.proposals import proposal_view
from orylunex.assistant.reads import Projects, brief_hash, chosen
from orylunex.assistant.repository import Mark
from orylunex.assistant.toolbox import Tool, ToolError, about
from orylunex.assistant.views import actor_view, compact, event_view, local_time, question_view
from orylunex.core.errors import InvalidError
from orylunex.core.http import StrictBody
from orylunex.questions.models import MAX_ANSWER_LENGTH, MAX_QUESTION_LENGTH
from orylunex.reports.models import MAX_BODY_LENGTH as MAX_REPORT_BODY
from orylunex.reports.models import MAX_TITLE_LENGTH as MAX_REPORT_TITLE
from orylunex.tasks.models import Page, ProjectsIn, TaskPatch, TaskSearch, TaskStatus, TaskType

MAX_MY_TASKS = 50
MAX_MY_QUESTIONS = 20
MAX_MY_PROPOSALS = 60
MAX_ACTIVITY = 50
MAX_ACTIVITY_HOURS = 24 * 30
MAX_COMMENT_LENGTH = 10_000  # as comments/service.py
MAX_MENTION_SHOWN = 500


class ClaimTaskInput(StrictBody):
    id: TaskRef
    version: Version


class ReleaseTaskInput(StrictBody):
    id: TaskRef
    version: Version
    reason: Annotated[
        StrictStr,
        Field(min_length=1, max_length=MAX_COMMENT_LENGTH, description="Markdown: why you give it back, as a comment"),
    ]


class AddCommentInput(StrictBody):
    id: Annotated[TaskRef, Field(description="The task")]
    body: Annotated[StrictStr, Field(min_length=1, max_length=MAX_COMMENT_LENGTH, description="Markdown")]


class MyWorkInput(StrictBody):
    projects: Projects | None = None


class RecentActivityInput(StrictBody):
    hours: Annotated[StrictInt, Field(ge=1, le=MAX_ACTIVITY_HOURS, description="How far back to look")] = 24
    projects: Projects | None = None
    limit: Annotated[StrictInt, Field(ge=1, le=MAX_ACTIVITY)] = MAX_ACTIVITY


class AskHumanInput(StrictBody):
    id: Annotated[TaskRef, Field(description="The task the question is about")]
    question: Annotated[
        StrictStr, Field(min_length=1, max_length=MAX_QUESTION_LENGTH, description="Markdown: one clear question")
    ]


class TeamStatusInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of a project where you are the PM")]


class PostReportInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of a project where you are the PM")]
    title: Annotated[StrictStr, Field(min_length=1, max_length=MAX_REPORT_TITLE, description="One line")]
    body: Annotated[StrictStr, Field(min_length=1, max_length=MAX_REPORT_BODY, description="Markdown")]


class AnswerQuestionInput(StrictBody):
    question_id: Annotated[QuestionRef, Field(description="From `my_work.questions_for_you`")]
    answer: Annotated[
        StrictStr | None,
        Field(min_length=1, max_length=MAX_ANSWER_LENGTH, description="Markdown: your answer, from the Brief"),
    ] = None
    pass_to_owner: Annotated[
        StrictBool, Field(description="true: the Brief does not answer it, and it waits for a person from now on")
    ] = False

    @model_validator(mode="after")
    def _one(self) -> "AnswerQuestionInput":
        if (self.answer is None) == (not self.pass_to_owner):
            raise InvalidError(EITHER_ANSWER)
        return self


class Team:
    def __init__(self, access: Access):
        self._a = access

    def my_work(self, data: MyWorkInput) -> dict[str, Any]:
        view, seen, me = self._a.view, self._a.seen, self._a.membership.agent.id
        # First, before any data: an event committed while this call reads is above the mark, so new again.
        now, top, before = seen.clock(), seen.newest_event_id(), seen.of(me)
        projects = chosen(self._a, data.projects)
        read_at = {p: before[p].seen_at for p in projects.ids if p in before}
        mine = TaskSearch(status="unfinished", assignee=me, project=projects)
        tasks, total = view.find(mine, Page(limit=MAX_MY_TASKS))
        zone = view.timezone()
        waiting, waiting_count = view.waiting(projects, MAX_MY_QUESTIONS)
        answered, answered_count = view.answered(projects, MAX_MY_QUESTIONS, read_at)
        for_me, for_me_count = view.questions_for_me(projects, MAX_MY_QUESTIONS)
        mentions, mentions_count = view.mentions_of_me(projects, MAX_MY_QUESTIONS, read_at)
        bounds = {p: before[p].event_id if p in before else None for p in projects.ids}
        comments, comments_count = view.comments_on_mine(projects, bounds, MAX_MY_QUESTIONS)
        proposals = view.proposals_of_mine(projects, read_at)
        self._mark(projects, top, now)
        return compact(
            {
                "tasks": view.rows(tasks),
                "tasks_left_out": total - len(tasks) or None,
                # The agent asked them all: `by` would name itself.
                "waiting_for_answer": [compact({**question_view(q, zone), "by": None}) for q in waiting],
                "waiting_for_answer_left_out": waiting_count - len(waiting) or None,
                # `by`: the agent that answered (its PM), or a person.
                "answered": [compact({**question_view(q, zone), "by": actor_view(q.answered_by)}) for q in answered],
                "answered_left_out": answered_count - len(answered) or None,
                "questions_for_you": [
                    compact(
                        {
                            "question_id": q.id,
                            "task": {"id": q.task_id, "title": q.task_title},
                            "asker": actor_view(q.asked_by),
                            "question": q.question,
                            "asked_at": local_time(q.asked_at, zone),
                            "escalates_at": local_time(view.escalates_at(q), zone),
                        }
                    )
                    for q in for_me
                ],
                "proposals": [
                    proposal_view(p, view.membership.code_of(p.project_id), zone) for p in proposals[:MAX_MY_PROPOSALS]
                ],
                "proposals_left_out": max(0, len(proposals) - MAX_MY_PROPOSALS) or None,
                "questions_for_you_left_out": for_me_count - len(for_me) or None,
                "mentioned_you": [
                    compact(
                        {
                            "task": {"id": event.task_id, "title": title},
                            "by": actor_view(event.actor),
                            "comment": _cut(str(event.changes.get("body", "")), MAX_MENTION_SHOWN),
                            "at": local_time(event.created_at, zone) if event.created_at else None,
                        }
                    )
                    for event, title in mentions
                ],
                "mentioned_you_left_out": mentions_count - len(mentions) or None,
                "comments_on_yours": [
                    compact(
                        {
                            "task": {"id": event.task_id, "title": title},
                            "by": actor_view(event.actor),
                            "comment": _cut(str(event.changes.get("body", "")), MAX_MENTION_SHOWN),
                            "at": local_time(event.created_at, zone) if event.created_at else None,
                        }
                    )
                    for event, title in comments
                ],
                "comments_on_yours_left_out": comments_count - len(comments) or None,
            }
        )

    def _mark(self, projects: ProjectsIn, top: int, now: datetime) -> None:
        """Leaves the seen marks of the covered projects to be written after the answer (Access.later): those not
        paused, where the agent is not a viewer, with `top` and `now`, the newest event id and the time
        read before the data."""
        membership, seen = self._a.membership, self._a.seen
        covered = {
            p: r
            for p, r in membership.roles.items()
            if p in projects.ids and p not in membership.paused and r != Role.VIEWER.value
        }
        if not covered:
            return
        briefs = {p.id: p.description for p in self._a.view.projects() if p.id in covered}
        marks = {p: Mark(top, brief_hash(briefs.get(p, "")), r, now) for p, r in covered.items()}
        me = membership.agent.id
        self._a.later(lambda conn: seen.record(conn, me, marks))

    def recent_activity(self, data: RecentActivityInput) -> dict[str, Any]:
        view = self._a.view
        zone = view.timezone()
        found = view.recent(data.hours, chosen(self._a, data.projects), data.limit)
        return {"events": [{"task": {"id": e.task_id, "title": title}, **event_view(e, zone)} for e, title in found]}

    def ask_human(self, data: AskHumanInput) -> dict[str, Any]:
        with about(f"task {data.id}"):
            _, to_pm = self._a.writes.ask(data.id, data.question)
        return {"asked": True, "to": "pm" if to_pm else "owner"}

    def answer_question(self, data: AnswerQuestionInput) -> dict[str, Any]:
        question = self._a.view.question_for_me(data.question_id)  # first: its texts name no item
        with about(f"question {data.question_id}"):
            if data.answer is not None:
                self._a.writes.answer(question, data.answer)
                return {"answered": True}
            self._a.writes.pass_on(question)
        return {"passed_to_owner": True}

    def claim_task(self, data: ClaimTaskInput) -> dict[str, Any]:
        view, me = self._a.view, self._a.membership.agent
        with about(f"task {data.id}"):
            task = view.task(data.id)
            if task.assignee_id is not None and task.assignee_id != me.id:
                # Whoever it is assigned to is on the agent's task: shown by name.
                owner = view.actor(task.assignee_id)
                raise ToolError(
                    f"Task {data.id} is assigned to {owner.name if owner else 'someone else'}: leave it, or ask the"
                    " people to assign it to you"
                )
            changes: TaskPatch = {"assignee_id": me.id}
            if task.status == TaskStatus.OPEN and task.type != TaskType.MILESTONE:
                changes["status"] = TaskStatus.IN_PROGRESS
            claimed = self._a.writes.update(data.id, data.version, changes)
        return {"task": view.rows([claimed])[0]}

    def team_status(self, data: TeamStatusInput) -> dict[str, Any]:
        view = self._a.view
        project_id = self._a.resolved.project(data.project)
        zone = view.timezone()
        members = []
        for member in view.team_status(project_id):
            last = member.last_activity
            members.append(
                compact(
                    {
                        "id": member.actor.id,
                        "name": member.actor.name,
                        "kind": member.actor.kind.value,
                        "role": member.actor.projects.get(project_id),
                        "specialty": member.actor.specialties.get(project_id),
                        "working_on": [{"id": t.id, "title": t.title} for t in member.working_on],
                        "in_progress": member.in_progress,
                        "unfinished": member.unfinished,
                        "done_today": member.done_today,
                        "questions_waiting": member.waiting_questions,
                        "last_activity": compact(
                            {
                                "type": last[0].type,
                                "at": local_time(last[0].created_at, zone) if last[0].created_at else None,
                                "task": {"id": last[0].task_id, "title": last[1]},
                            }
                        )
                        if last
                        else None,
                    }
                )
            )
        return {"project": data.project, "members": members}

    def post_report(self, data: PostReportInput) -> dict[str, Any]:
        project_id = self._a.resolved.project(data.project)
        self._a.writes.report(project_id, data.title, data.body)
        return {"posted": True}

    def release_task(self, data: ReleaseTaskInput) -> dict[str, Any]:
        with about(f"task {data.id}"):
            released = self._a.writes.release(data.id, data.version, data.reason)
        return {"task": self._a.view.rows([released])[0]}

    def add_comment(self, data: AddCommentInput) -> dict[str, Any]:
        with about(f"task {data.id}"):
            self._a.writes.comment(data.id, data.body)
        return {"commented": True}

    def reading_tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "my_work",
                "Your inbox, read from what is there now: start every work cycle with it. Your unfinished tasks in your"
                " projects (or in those of `projects`), up to 50, the most urgent first: work handed to you is work"
                " assigned to you. The questions you asked that still wait (`waiting_for_answer`), and the answers to"
                " yours of the last 7 days, or since your last `my_work` (`answered`: `by` is the PM that answered, or"
                ' a person: `kind: "person"`). As a PM, the questions your team asked you (`questions_for_you`, the'
                " oldest first, with the `question_id` that `answer_question` takes, and `escalates_at`, when it goes"
                " to the people if you have not answered), and your proposals that wait or were decided lately"
                " (`proposals`, with the `reason` of one sent back or void; `get_proposal` shows one in full)."
                " The comments that call you (`mentioned_you`), and the comments by others on your unfinished tasks"
                " since your last `my_work` (`comments_on_yours`).",
                MyWorkInput,
                self.my_work,
            ),
            Tool(
                "team_status",
                "As the PM of a project, by its code: each member of its team (the people and its agents, with their"
                " role) with its work there: up to 3 tasks in progress (the latest changed first) and how many,"
                " unfinished, done today, its questions still waiting (to you or to a person), and the last thing it"
                " did there. Counted over that project only.",
                TeamStatusInput,
                self.team_status,
            ),
            Tool(
                "recent_activity",
                "What changed lately on the tasks of your projects (or of those of `projects`), newest first, and who"
                ' changed it (`by`: an agent, or a person: `kind: "person"`; none, with `via` "scheduler": Orylunex'
                " itself): to catch up with the team before you plan or report.",
                RecentActivityInput,
                self.recent_activity,
            ),
        ]

    def writing_tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "claim_task",
                "Take a task to work on: it is assigned to you and, if it is open, set in progress. Take an unassigned"
                " one only when nothing is assigned to you, and one of your specialty. Refused if it is assigned to"
                " someone else, or if it changed since you read it (read it again).",
                ClaimTaskInput,
                self.claim_task,
                writes=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "release_task",
                "Give back a task assigned to you that you cannot finish: it is assigned to nobody, goes back to the"
                " project's first Open status if it was in progress, and `reason` is added as a comment, for the PM"
                " and whoever takes it next. One change. Refused if it is not assigned to you, is finished, or changed"
                " since you read it.",
                ReleaseTaskInput,
                self.release_task,
                writes=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "ask_human",
                "Ask a question about a task, when the Brief, the tasks and their history do not answer. It goes to the"
                " PM of the task's project (`to`: \"pm\"); the PM's own questions, and those of a project without an"
                ' active PM, go to the people (`to`: "owner"). A question to the PM goes to the people if it is not'
                " answered within 4 hours. Never ask again what waits or was answered (`my_work`). Do not wait for the"
                " answer: work on something else, and read it in `my_work` later. Ask one clear question; never ask for"
                " secrets.",
                AskHumanInput,
                self.ask_human,
                writes=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "answer_question",
                "As the PM of the question's project: answer a question your team asked you (`answer`), from the"
                " Brief, or pass it on to the people (`pass_to_owner: true`) when the Brief does not answer it; it then"
                " waits for a person, and its asker gets that person's answer. Never ask the people the same thing"
                " again with `ask_human`. `question_id` comes from `my_work.questions_for_you`.",
                AnswerQuestionInput,
                self.answer_question,
                writes=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "post_report",
                "As the PM of a project, by its code: post a report to the people, shown on the project's page: where"
                " the project stands against its Brief, what was done, what is late or at risk, and what you need."
                " Markdown; kept as posted. At most 20 a day per project.",
                PostReportInput,
                self.post_report,
                writes=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "add_comment",
                "Comment on a task, in markdown: what you did, found or need, for the people and the other agents. The"
                " task itself does not change. To call someone, write `@` and their id (`get_brief.team`)."
                " Never put secrets in a comment.",
                AddCommentInput,
                self.add_comment,
                writes=True,
                changes=lambda _data: 1,
            ),
        ]


def _cut(text: str, limit: int) -> str:
    """`text`, cut at `limit` characters with what is missing said."""
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text) - limit} more characters: `get_task`)"
