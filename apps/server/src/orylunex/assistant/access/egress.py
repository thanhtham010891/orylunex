"""Barrier 3, the output check: every result and every refusal is
checked before it leaves the call's transaction. A result field nobody classified, or a value naming a thing outside the
agent's projects, turns the answer into the generic error (fail closed): a mistake in the other barriers becomes an
error, never a leak."""

import logging
import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.errors import GENERIC, FinalError

log = logging.getLogger("orylunex.assistant")

# Paths: keys joined by ".", "[]" for the items of a list. "*." in front matches any start (or none).
TASK_ROW = [
    "id",
    "version",
    "title",
    "type",
    "project",
    "status",
    "status_id",
    "status_name",
    "priority",
    "assignee.id",
    "assignee.name",
    "start_date",
    "start_time",
    "due",
    "due_time",
    "resume_on",
    "overdue",
    "blocked",
    "tags[]",  # its items: an empty list has no leaf
    "has_description",
    "schedule.run_no",
    "blocked_by_outside",
    "blocks_outside",
    "mentioned_in_outside",
]
BRIEF = ("id", "title", "status", "due")

PROPOSAL = (
    *("tool", "why", "not_tried", "state", "waits_for", "proposed_at", "decided_at", "reason"),
    *("decided_by.name", "decided_by.kind"),
)

REFERENCES: dict[str, str] = {
    **dict.fromkeys(("page.id", "page.below", "pages[].id", "named_pages[].id", "mentioned_you[].page.id"), "page"),
    **dict.fromkeys(("wiki.pages[].id", "wiki.pages[].below", "waiting[].below", "waiting[].before"), "page"),
    "changes[].page": "page",
    # Tasks: a task of a member project (in the trash too: a dry run's or the history's).
    **dict.fromkeys(("*.id", "*.task.id", "*.task", "*.blocker", "critical_path.task_ids[]"), "task"),
    **dict.fromkeys(("critical_path.tasks[]", "tasks[].blocked_by[]", "*.blocked_by[].id", "*.blocks[].id"), "task"),
    **dict.fromkeys(("*.mentions[].id", "*.mentioned_in[].id", "*.blocker.id", "events[].task.id"), "task"),
    **dict.fromkeys(("*.changes.task.id",), "task"),
    "*.status_id": "status",
    "*.statuses[].id": "status",
    "attachments[].id": "attachment",
    "attachment.id": "attachment",
    "*.project": "code",
    "projects[].code": "code",
    "project.code": "code",
    **dict.fromkeys(("*.changes.project.from.code", "*.changes.project.to.code", "*.changes.project.code"), "code"),
    "code": "code",  # get_brief
    # ready: the milestones, and those waiting for their PM, are tasks.
    "tasks[].milestone": "task",
    "pm.handover[]": "task",
    # ready, for the whole team; begin_merge
    **dict.fromkeys(
        ("finished[]", "team.waits_to_end[]", "team.unreported[]", "team.merges[].milestone", "milestone"), "task"
    ),
    "team.teammates[].tasks[].milestone": "task",
    "team.merges[].proposal": "proposal",
    "team.teammates[].id": "actor",
    # A question waiting for this agent, as its PM (my_work.questions_for_you).
    "*.question_id": "question",
    **dict.fromkeys(
        ("proposal", "replaces[]", "waiting[].proposal", "proposals[].proposal", "earlier[].proposal"), "proposal"
    ),
    **dict.fromkeys(("changes[].blocked_by", "named[].id"), "task"),
    # Actors the agent sees: the people, and the agents of its projects.
    **dict.fromkeys(
        (
            "projects[].pm.id",
            "pm.id",
            "members[].id",
            "updated_by.id",  # get_brief: the person who last changed the Brief, or agreed to its change
        ),
        "actor",
    ),
}

EXEMPT = {
    # Actors on a member task, and the team.
    "*.assignee.id",
    "*.by.id",
    # The asker and the answerer of a question of a member task, even once out of the project.
    "questions_for_you[].asker.id",
    "questions[].answered_by.id",
    "team[].id",
    "you.id",
    *("page.edited_by.id", "page.confirmed_by.id"),  # of a page of a member project, even once out of it
    *("decided_by.id", "proposals[].decided_by.id", "earlier[].decided_by.id"),  # the people who decide
    "*.changes.assignee.from.id",
    "*.changes.assignee.to.id",
    # ready: whoever has a task of the project, by id only.
    "actor",
    "milestones[].open[].assignee",
    "loose[].assignee",
    # Links to tasks the agent does not see, counted only.
    "*.blocked_by_outside",
    "*.blocks_outside",
    "*.mentioned_in_outside",
    "conflicts_with_outside",
}

_HISTORY_CHANGES = [
    # created
    "title",
    # updated: a field's {from, to}; the description by its lengths
    *(f"{f}.{s}" for f in ("title", "priority", "due", "due_time", "start_date") for s in ("from", "to")),
    *(f"{f}.{s}" for f in ("start_time", "status") for s in ("from", "to")),
    *(f"{f}.{s}" for f in ("description", "resume_on") for s in ("from", "to")),
    "description.ticked",
    "tags.from[]",
    "tags.to[]",
    "resumed",
    # a project, status or assignee before or after: None for none (Home, no status, nobody)
    *(f"{f}.{s}" for f in ("status_name", "project", "assignee") for s in ("from", "to")),
    *(f"status_name.{s}.{k}" for s in ("from", "to") for k in ("name", "outside")),
    *(f"project.{s}.{k}" for s in ("from", "to") for k in ("name", "outside")),
    *(f"assignee.{s}.{k}" for s in ("from", "to") for k in ("name", "kind")),
    # trashed
    "reason",
    "project.name",
    "project.outside",
    # dependency_added, dependency_removed
    "task.title",
    "task.outside",
    # attachment_added, attachment_deleted
    "filename",
    "size",
    # commented
    "body",
    # asked, answered
    "question",
    "answer",
]

PLAIN = {
    # overview
    *[
        "today",
        "weekday",
        "timezone",
        "working_days[]",
        "holidays[].date",
        "holidays[].name",
        "projects_left_out",
        "overdue",
    ],
    *(f"projects[].{k}" for k in ("name", "description", "role", "tasks", "unfinished", "not_shown")),
    *(f"projects[].statuses[].{k}" for k in ("name", "category")),
    "you.name",
    "you.kind",
    # Who did something: "person" for a person; an agent has none.
    "*.by.kind",
    "questions[].answered_by.kind",
    "team[].name",
    "team[].kind",
    # task rows, wherever they are
    *(f"*.{k}" for k in TASK_ROW),
    # lists and paging
    "total",
    "more.left",
    "more.next_offset",
    "*_left_out",
    # get_task
    "description",
    *(f"{kind}[].{k}" for kind in ("blocked_by", "blocks", "mentions", "mentioned_in") for k in BRIEF),
    *(f"questions[].{k}" for k in ("task.title", "by.name", "question", "asked_at", "answer", "answered_at")),
    *(f"*.{k}" for k in ("filename", "type", "size", "added", "readable")),
    *(f"comments[].{k}" for k in ("at", "by.name", "body")),
    *(f"history[].{k}" for k in ("at", "type", "by.name", "via")),
    *(f"history[].changes.{k}" for k in _HISTORY_CHANGES),
    # get_plan
    "critical_path.working_days",
    "last_due_date",
    *(f"baseline.{k}" for k in ("saved_at", "last_due_date", "last_due_date_now", "slip_working_days")),
    *(f"tasks[].{k}" for k in ("working_days", "critical", "slack_days", "baseline_due", "slip_days")),
    *(f"conflicts[].{k}" for k in ("type", "task.title", "blocker.title", "starts", "starts_time")),
    *(f"conflicts[].{k}" for k in ("blocker_due", "blocker_due_time")),
    # get_brief
    "name",
    "brief",
    "hash",
    "updated_at",
    "updated_by.name",
    "updated_by.kind",
    "statuses[].name",
    "statuses[].category",
    "team[].role",
    "team[].specialty",
    "team[].about",
    "team[].model",
    "team[].specialties[].specialty",
    "pm",  # null in get_brief when the project has no active PM
    "pm.name",
    "projects[].pm.name",
    "questions[].answered_by.name",
    # the wiki: get_brief, get_task, read_wiki
    *(f"{at}pages[].{k}" for at in ("", "wiki.") for k in ("title", "agreed")),
    "pages[].excerpt",
    *("waiting[].text", "waiting[].trash", "wiki.hash", "wiki.pages[].empty", "named_pages[].title"),
    *(f"page.{k}" for k in ("text", "edited_at", "agreed")),
    *(f"page.{who}.{k}" for who in ("edited_by", "confirmed_by") for k in ("name", "kind")),
    # my_work, recent_activity
    *(f"{kind}[].{k}" for kind in ("waiting_for_answer", "answered") for k in ("task.title", "by.name")),
    *(f"{kind}[].{k}" for kind in ("waiting_for_answer", "answered") for k in ("question", "asked_at")),
    *(f"{kind}[].{k}" for kind in ("waiting_for_answer", "answered") for k in ("answer", "answered_at")),
    *(f"questions_for_you[].{k}" for k in ("question", "asked_at", "escalates_at", "asker.name", "task.title")),
    *(f"mentioned_you[].{k}" for k in ("task.title", "page.title", "by.name", "comment", "at")),
    # has_work: reasons and counts only
    "work",
    "new[]",
    "actionable",
    "questions_waiting",
    *(f"events[].{k}" for k in ("task.title", "at", "type", "by.name", "via")),
    *(f"events[].changes.{k}" for k in _HISTORY_CHANGES),
    # ready: ids, counts and the names of the project's statuses
    *["cursor", "paused", "statuses[]", "tasks[].turn", "changes_left"],
    *(f"milestones[].{k}" for k in ("tasks", "open[].status_name", "open[].waits", "open[].person", "open[].persons")),
    "loose[].waits",
    "loose[].person",
    "loose[].persons",
    *(f"pm.{k}" for k in ("turn", "activity", "brief", "held")),
    *("team.decided", "team.waits_person", "team.merges[].commit", "team.teammates[].tasks[].turn"),
    *(f"team.teammates[].{k}" for k in ("agent", "name", "model")),
    # open_session, renew_session, begin_merge, end_merge: only the runner's routes ask them
    *("session", "agent", "token", "seconds", "begun", "commit", "state", "reason"),
    *(f"notes[].{k}" for k in ("event", "who", "by_a_person", "text")),
    # get_task in a session; update_tasks
    "comments_next_offset",
    "warnings[]",
    # team_status: its task ids and titles are those of task rows (*.id, *.title, *.type)
    *(f"members[].{k}" for k in ("name", "kind", "role", "specialty", "in_progress", "unfinished", "done_today")),
    "members[].questions_waiting",
    "members[].last_activity.at",
    # project_health: its counts; its task lists are task rows
    "done",
    "critical_path_end",
    "latest_milestone_due",
    # read_attachment
    "characters",
    "offset",
    "text",
    "next_offset",
    "width",
    "height",
    "note",
    "page_count",
    *(f"pages[].{k}" for k in ("page", "text", "note")),
    "next_page",
    # the writes
    "saved",
    "project.name",
    "tasks[].ref",
    "without_due_date[]",
    "added",
    "removed",
    "trashed",
    "can_be_restored_for_days",
    "commented",
    "asked",
    "to",
    "answered",
    "passed_to_owner",
    "posted",
    "days",
    "plan",
    "stay_outside",
    *(f"tasks[].{k}.{s}" for k in ("start_date", "due") for s in ("from", "to")),
    "last_due.from",
    "last_due.to",
    # proposals: a call that waits, my_work, get_proposal
    "waits_for",
    *(f"{at}{k}" for at in ("", "proposals[].", "earlier[].") for k in PROPOSAL),
    *(f"changes[].{k}" for k in ("act", "new", "title", "milestone", "blocked_by_new")),
    *(f"changes[].fields[].{k}" for k in ("name", "before", "after")),
    "problem",
    *(f"texts[].{k}" for k in ("agreed", "now")),
    *(f"plan_outcome.{k}" for k in ("working_days", "last_due_date", "conflicts_left_out")),
    *(f"plan_outcome.{k}[].new" for k in ("critical_path", "without_due_date")),
    *(f"plan_outcome.conflicts[].{k}" for k in ("of.new", "waits_for.new", "starts", "blocker_due")),
    # get_brief: the tasks the Brief names
    *(f"named[].{k}" for k in ("title", "finished", "only_people_wrote")),
    # set_team
    "changed[]",
    "dismissed[].name",
    "dismissed[].tasks_to_you",
    "made[]",
}


def _specificity(pattern: str, path: str) -> int | None:
    """How closely `pattern` matches `path` (an exact pattern beats any `*`, a longer end beats a shorter one); None
    if it does not."""
    if not pattern.startswith("*"):
        return 10_000 if pattern == path else None
    end = pattern[1:]
    if end.startswith("."):
        return len(end) if path == end[1:] or path.endswith(end) else None
    return len(end) if path.endswith(end) else None


TABLE: dict[str, tuple[str, str | None]] = {
    **dict.fromkeys(PLAIN, ("plain", None)),
    **dict.fromkeys(EXEMPT, ("exempt", None)),
    **{p: ("reference", kind) for p, kind in REFERENCES.items()},
}


@lru_cache(maxsize=4096)
def _classify(path: str) -> tuple[str, str | None] | None:
    """('reference', kind), ('exempt', None) or ('plain', None) for a key path, by its most specific pattern; None:
    nobody classified it. Cached: a path is made of keys, not values, and an answer repeats the same few paths."""
    best: tuple[int, tuple[str, str | None]] | None = None
    for pattern, found in TABLE.items():
        score = _specificity(pattern, path)
        if score is not None and (best is None or score > best[0]):
            best = (score, found)
    return None if best is None else best[1]


def leaves(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    """(path, value) of every leaf of a JSON value."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for item in value:
            yield from leaves(item, f"{path}[]")
    else:
        yield path, value


class Refused(Exception):
    def __init__(self, pattern: str):
        super().__init__(pattern)
        self.pattern = pattern


class EgressGuard:
    def __init__(self, membership: Membership, lookup: Lookup):
        self._m = membership
        self._lookup = lookup

    def result(self, tool: str, result: dict[str, Any]) -> None:
        """Refuses (ToolError with the generic text) a result with a field nobody classified, or with a reference to
        a thing outside the agent's projects. Logs the tool and the path only, never a value."""
        try:
            self._check(result)
        except Refused as refused:
            log.error("tool %s: its answer was refused at %s", tool, refused.pattern)
            raise FinalError(GENERIC) from None

    def _check(self, result: dict[str, Any]) -> None:
        wanted: dict[str, dict[Any, str]] = {
            "task": {},
            "page": {},
            "status": {},
            "attachment": {},
            "code": {},
            "question": {},
            "proposal": {},
            "actor": {},
        }
        for path, value in leaves(result):
            found = _classify(path)
            if found is None:
                raise Refused(path)
            what, kind = found
            if what != "reference" or kind is None or value is None:
                continue
            if kind == "task" and isinstance(value, str):
                continue  # a task of a plan named by its ref: this call's own
            wanted[kind][value] = path
        inside = self._m.projects
        checks = (
            ("task", self._lookup.any_tasks),
            ("page", self._lookup.pages),
            ("status", self._lookup.statuses),
            ("attachment", self._lookup.attachments),
            ("proposal", self._lookup.proposals),
        )
        for kind, where in checks:
            values = wanted[kind]
            if not values:
                continue
            if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
                raise Refused(next(iter(values.values())))
            found_in = where(values)
            for value, path in values.items():
                if found_in.get(value) not in inside:
                    raise Refused(path)
        for value, path in wanted["code"].items():
            if not isinstance(value, str) or self._m.codes.get(value) is None:
                raise Refused(path)
        for kind in ("question", "actor"):
            if any(not isinstance(v, int) or isinstance(v, bool) for v in wanted[kind]):
                raise Refused(next(iter(wanted[kind].values())))
        if wanted["question"]:
            # A question of a member task, sent to this agent: the only ones whose id it may see.
            questions = self._lookup.questions(wanted["question"])
            for value, path in wanted["question"].items():
                question = questions.get(value)
                if question is None or question[0] not in inside or question[1] != self._m.agent.id:
                    raise Refused(path)
        if wanted["actor"]:
            seen = self._lookup.actors(wanted["actor"], inside)
            for value, path in wanted["actor"].items():
                if value not in seen:
                    raise Refused(path)

    # ---------------- refusals ----------------

    NUMBERS = re.compile(
        r"(?:(?<!run )#|\b[Tt]ask |\b[Ss]tatus |\b[Aa]ttachment )(\d+)|\bPage (\d+)(?= (?:not found|is |keeps ))"
    )
    """A page only as this server words it: `Page 404` may be how an agent named a task of its plan."""
    QUESTIONS = re.compile(r"\b[Qq]uestion (\d+)")
    CODES = re.compile(r"\b[Pp]roject ([A-Z][A-Z0-9-]{1,9})\b")

    def error(self, tool: str, text: str, named: set[int | str]) -> str:
        """`text`, or the generic text if it names a number or a code that is neither a reference of the call's input
        (`named`) nor a thing of the agent's projects."""
        named_numbers = {n for n in named if isinstance(n, int)}
        if {int(n) for n in self.QUESTIONS.findall(text)} - named_numbers:
            # A question is named only by the id the call was given: never looked up as anything else.
            log.error("tool %s: its refusal was replaced: it named another question", tool)
            return GENERIC
        numbers = {int(a or b) for a, b in self.NUMBERS.findall(text)} - named_numbers
        codes = set(self.CODES.findall(text)) - {c for c in named if isinstance(c, str)} - set(self._m.codes)
        inside = self._m.projects
        if numbers:
            tasks = self._lookup.any_tasks(numbers)
            statuses = self._lookup.statuses(numbers)
            attachments = self._lookup.attachments(numbers)
            pages = self._lookup.pages(numbers)
            for n in numbers:
                if not any(found.get(n) in inside for found in (tasks, pages, statuses, attachments)):
                    log.error("tool %s: its refusal was replaced: it named something unknown", tool)
                    return GENERIC
        if codes:
            log.error("tool %s: its refusal was replaced: it named an unknown project", tool)
            return GENERIC
        return text
