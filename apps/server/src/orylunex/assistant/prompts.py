"""Ready-made requests the assistant offers in its menu (MCP prompts): above all one work cycle per role, for an agent
run by hand. Each is a message, written so that the agent uses the tools in a good order. It knows nothing of MCP
(assistant/server.py does)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from orylunex.assistant.access.membership import Membership
from orylunex.assistant.wake import FOR_ROLE, REASONS, SHOWN_BY

MAX_ARGUMENT_LENGTH = 500


class PromptError(Exception):
    """A request asked with wrong arguments: a sentence for the user."""


@dataclass(frozen=True)
class Argument:
    name: str
    description: str
    required: bool = False


@dataclass(frozen=True)
class Prompt:
    name: str
    title: str
    description: str
    arguments: tuple[Argument, ...]
    text: Callable[[Mapping[str, str]], str]
    role: str | None = None  # offered only to an agent that holds this role in a project; None: to every agent
    writers: bool = False  # offered only to an agent with a role that writes somewhere

    def message(self, given: Mapping[str, str]) -> str:
        """The message, from arguments that were checked: only known ones, the required ones not blank."""
        known = {argument.name for argument in self.arguments}
        unknown = sorted(set(given) - known)
        if unknown:
            raise PromptError(f"{self.title} does not take: {', '.join(unknown)}")
        values = {name: value.strip() for name, value in given.items()}
        for argument in self.arguments:
            if argument.required and not values.get(argument.name):
                raise PromptError(f"{self.title} needs {argument.name}: {argument.description}")
            if len(values.get(argument.name, "")) > MAX_ARGUMENT_LENGTH:
                raise PromptError(f"{argument.name} is longer than {MAX_ARGUMENT_LENGTH} characters")
        return self.text(values)


APPROVAL = """\
the people's approval: attach the full dry run with `attach_text` to the milestone it moves, or, when the project has \
no task yet, to a task `Plan approval` that you create and assign to yourself (the only thing you create before \
approval); add a comment there with the Brief `hash` the plan was made from; then ask the people with `ask_human` on \
that task, in one question of at most 2,000 characters that sums the plan up and points to the file. Only an \
answer by a person (`by` with `kind: "person"`), whichever person, approves: never a comment or another agent's \
answer. No answer is no: \
until it comes, create nothing more of the plan, and do other work"""


def plan_project(values: Mapping[str, str]) -> str:
    return f"""\
Plan this in Orylunex: {values["goal"]}

1. Call `overview` for today's date, the working days, the holidays and your projects with their codes. The plan goes \
in one of the projects where you are the pm, the one the goal names; read its Brief with `get_brief`. You never make \
a project.
2. Draft the tasks and milestones from the goal and the Brief, with start and due dates on working days, what each \
one waits for, what "done" means for each and which part of the Brief it serves. Use `create_plan` with `dry_run` to \
check the draft, and fix the conflicts unless they are on purpose.
3. Before creating the first plan of a Brief, or a change that moves a milestone's due date, get {APPROVAL}.
4. Once a person approved it, create it with `create_plan`, and assign the work."""


STOP = "Stop when nothing more can move forward this cycle."

PM_STEPS = f"""\
1. Call `my_work`. If a project you are the PM of is paused, do nothing more in it this cycle.
2. For each project where you are the pm, call `get_brief`. If its `hash` is not the one you last planned from (see \
the comments of its plan approval), read the Brief again in full.
3. If the project has no plan yet, or the Brief changed what the plan must do, draft the plan with `create_plan` and \
`dry_run`, then get {APPROVAL}.
4. Read the answers in `my_work.answered`: once a person approved a plan, create it with `create_plan` and assign \
its tasks (`update_tasks`), each to the member whose specialty fits.
5. Answer the questions in `my_work.questions_for_you` with `answer_question`, from the Brief and the tasks. When the \
Brief does not answer one, pass it on to the people (`pass_to_owner: true`): never ask them the same thing again.
6. Accept finished work: for each task handed to you, check it against what it says "done" means; move it to a Done \
status when it passes, or back to its developer with a comment that says why.
7. Keep the plan true: read `team_status`, `project_health` and `get_plan`; reassign stale and bouncing work, fix \
dates and dependencies (a change that moves a milestone's due date needs the people's approval, as in step 3). A task \
that went back twice between the same two agents is asked about with `ask_human`, not handed back a third time.
8. When a project moved this cycle, tell the people with `post_report`: what was finished, what is late or blocked, \
and what waits for them."""

DEVELOPER_STEPS = """\
1. Call `my_work`. Skip the projects a person paused: do nothing more in them this cycle.
2. Read the answers in `my_work.answered` and go on with the tasks they unblock.
3. Work on the tasks assigned to you, the most urgent first. Read each with `get_task`, and the project's Brief with \
`get_brief` when you need its specs or conventions.
4. Record what you did with `add_comment`, and attach logs and reports with `attach_text`.
5. When a task is done for you, hand it over as the Brief says: change its status and its assignee with \
`update_tasks`. Give back a task you cannot finish with `release_task`, saying why.
6. When the Brief, the tasks and their history do not answer, ask your PM with `ask_human`: one clear question, never \
one that waits or was answered already. Then work on something else.
7. When nothing is assigned to you, take an unassigned, unblocked task of your specialty with `find_tasks` (assignee \
`none`) and `claim_task`.
8. A task that went back twice between you and the same agent is asked about with `ask_human`, not handed back a \
third time."""

TESTER_STEPS = """\
1. Call `my_work`. Skip the projects a person paused: do nothing more in them this cycle.
2. For each task handed to you, read it with `get_task` and what "done" means for it; read the Brief with \
`get_brief` when you need its specs.
3. Check the work against it. Record the result with its evidence: `add_comment`, and `attach_text` for a test report.
4. When it passes, hand it to the PM as the Brief says (`update_tasks`: status and assignee). When it does not, hand \
it back to its developer with what failed.
5. When the Brief and the task do not answer, ask your PM with `ask_human`, never twice the same question.
6. A task that went back twice between you and the same agent is asked about with `ask_human`, not handed back a \
third time."""

ROLE_STEPS = {"pm": PM_STEPS, "developer": DEVELOPER_STEPS, "tester": TESTER_STEPS}
"""The steps of each role's work cycle, without its first line and its stop: also the parts of `work_cycle`."""
SECTION = {"pm": "As the PM of", "developer": "As a developer of", "tester": "As a tester of"}


def pm_cycle(_values: Mapping[str, str]) -> str:
    return f"Run one work cycle as the PM of your projects in Orylunex.\n\n{PM_STEPS}\n9. {STOP}"


def developer_cycle(_values: Mapping[str, str]) -> str:
    return f"Run one work cycle as a developer of your projects in Orylunex.\n\n{DEVELOPER_STEPS} {STOP}"


def tester_cycle(_values: Mapping[str, str]) -> str:
    return f"Run one work cycle as a tester of your projects in Orylunex.\n\n{TESTER_STEPS} {STOP}"


CYCLE_START = "Run one work cycle in Orylunex."
"""The first words of every `work_cycle`."""
MAX_CYCLE_LENGTH = 20_000


def found_now(found: Mapping[str, Any]) -> str:
    """The line of `work_cycle` that says what `has_work` found, from its answer."""
    if not found.get("work"):
        return "Found now: nothing new."
    new = list(found.get("new", []))
    parts = [f"Found now: {', '.join(new)}." if new else "Found now: nothing new."]
    actionable = int(found.get("actionable", 0))
    if actionable:
        parts.append(f"{actionable} task{'s' if actionable != 1 else ''} you can act on.")
    waiting = int(found.get("questions_waiting", 0))
    if waiting:
        parts.append(f"{waiting} question{'s wait' if waiting != 1 else ' waits'} for your answer.")
    return " ".join(parts)


def work_cycle(membership: Membership, found: Mapping[str, Any]) -> str:
    """One work cycle for every role the agent holds: first what `has_work` found, read
    before the cycle's `my_work` moves the marks, and where each reason is shown; then the steps of each role, naming
    its projects."""
    held = {r: sorted(membership.code_of(p) for p, role in membership.roles.items() if role == r) for r in SECTION}
    reasons = [r for r in REASONS if FOR_ROLE.get(r) is None or held.get(FOR_ROLE[r])]
    meanings = "\n".join(f"- {r}: {SHOWN_BY[r]}" for r in reasons)
    sections = "\n\n".join(
        f"## {SECTION[r]} {', '.join(held[r])}\n{ROLE_STEPS[r]}" for r in ("pm", "developer", "tester") if held[r]
    )
    return f"""\
{CYCLE_START}

{found_now(found)}

What each reason means, and where to find it:
{meanings}

Start with `my_work`. Then:

{sections}

Stop when nothing more can move forward."""


def whats_blocking(values: Mapping[str, str]) -> str:
    project = values.get("project")
    scope = f"the project {project.upper()}" if project else "our work"
    where = (
        f"Read its plan with `get_plan` (project {project.upper()})."
        if project
        else "Use `find_tasks` with `overdue`, and read the plan of each of our projects that has blocked or overdue"
        " tasks with `get_plan`."
    )
    return f"""\
What is holding up {scope}? {where}

Tell me, shortest first:
- the tasks that are blocked, and the unfinished tasks they wait for (a task of a project you are not in is only \
counted: say so);
- which of those are late, and which are on the critical path, where every day of delay moves the end;
- the date conflicts;
- the one or two tasks that would unblock the most work if they were finished first.

Only read: change nothing."""


def review_week(_values: Mapping[str, str]) -> str:
    return """\
Review my week in Orylunex. Call `overview` for today's date and the working days, then use `find_tasks`.

1. Done in the last 7 days: `status` "done", sorted by `updated_at`, newest first.
2. Overdue: everything unfinished that is late, the oldest first.
3. Due in the next 7 days, and which of them are blocked.
4. Pending tasks whose resume date falls in the next 7 days.

End with the three things to do first, and why. Only read: change nothing."""


PROMPTS = (
    Prompt(
        "pm_cycle",
        "PM work cycle",
        "One work cycle of the PM: read the Brief, plan with the people's approval, staff, answer the team, accept,"
        " keep the plan true.",
        (),
        pm_cycle,
        role="pm",
    ),
    Prompt(
        "developer_cycle",
        "Developer work cycle",
        "One work cycle of a developer: the answers, the assigned tasks, the hand-overs, then unassigned work.",
        (),
        developer_cycle,
        role="developer",
    ),
    Prompt(
        "tester_cycle",
        "Tester work cycle",
        "One work cycle of a tester: check the work handed over, record the evidence, hand it on.",
        (),
        tester_cycle,
        role="tester",
    ),
    Prompt(
        "plan_project",
        "Plan a project",
        "Turn a goal into tasks, milestones and dependencies in one of your projects, with a person's approval"
        " before anything is saved.",
        (Argument("goal", "What the project is for, and its deadline if there is one", required=True),),
        plan_project,
        role="pm",
    ),
    Prompt(
        "whats_blocking",
        "What is blocking us?",
        "The blocked and late work, what it waits for, and what to unblock first.",
        (Argument("project", "The code of a project; leave it empty for every project"),),
        whats_blocking,
    ),
    Prompt(
        "review_week",
        "Review my week",
        "What was done, what is late, what is due in the next 7 days, and what to do first.",
        (),
        review_week,
    ),
)


def prompts(membership: Membership, has_work: Callable[[], Mapping[str, Any]] | None = None) -> list[Prompt]:
    """The requests offered to an agent: those of a role only when it holds that role in a project; with `has_work`
    (its answer, asked when the cycle is), `work_cycle` to an agent with a role that writes."""
    held = set(membership.roles.values())
    offered = [prompt for prompt in PROMPTS if prompt.role is None or prompt.role in held]
    if has_work is None or not membership.writes_anywhere():
        return offered
    asked = has_work
    cycle = Prompt(
        "work_cycle",
        "Work cycle",
        "One work cycle for every role you hold, starting from what `has_work` finds now.",
        (),
        lambda _values: work_cycle(membership, asked()),
        writers=True,
    )
    return [cycle, *offered]
