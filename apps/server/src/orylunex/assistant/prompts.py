"""Ready-made requests the assistant offers in its menu (MCP prompts): above all the work cycle of a PM run by
hand. Each is a message, written so that the agent uses the tools in a good order. It knows nothing of MCP
(assistant/server.py does)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from orylunex.actors.models import Role
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.session_texts import LEADING
from orylunex.assistant.wake import REASONS, SHOWN_BY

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
    of_a_pm: bool = False  # offered only to the PM of a project; False: to every agent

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


def plan_project(values: Mapping[str, str]) -> str:
    return f"""\
Plan this in Orylunex: {values["goal"]}

1. Call `overview` for today's date, the working days, the holidays and your projects with their codes. The plan goes \
in one of the projects where you are the pm, the one the goal names; read its Brief with `get_brief`. You never make \
a project.
2. Draft the tasks and milestones from the goal and the Brief, with start and due dates on working days, what each \
one waits for, what "done" means for each and which part of the Brief it serves, and the tag that fits, if \
the Brief has rules by tag and one does. Use `create_plan` with `dry_run` to \
check the draft, and fix the conflicts unless they are on purpose.
3. Create it with `create_plan`. Give your reasons in `why`: a plan with a milestone waits until a person agreed to it.
4. Once it was agreed (`proposals` in `my_work`), form the team it needs (`set_team`) and assign the work."""


STOP = "Stop when nothing more can move forward this cycle."

PM_STEPS = LEADING


def pm_cycle(_values: Mapping[str, str]) -> str:
    start = "Run one work cycle in Orylunex as the PM of your projects: bring each to what its Brief asks."
    return f"{start}\n\n{PM_STEPS}\n\n{STOP}"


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
    """One work cycle of a PM: first what `has_work` found, read before the cycle's `my_work` moves the marks, and
    where each reason is shown; then the steps, naming its projects."""
    led = sorted(membership.code_of(p) for p, role in membership.roles.items() if role == Role.PM.value)
    meanings = "\n".join(f"- {r}: {SHOWN_BY[r]}" for r in REASONS)
    return f"""\
{CYCLE_START}

{found_now(found)}

What each reason means, and where to find it:
{meanings}

Start with `my_work`. Then:

## As the PM of {", ".join(led)}
{PM_STEPS}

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
        "One work cycle of the PM: read the Brief, form the team, plan, give out the work, help and accept.",
        (),
        pm_cycle,
        of_a_pm=True,
    ),
    Prompt(
        "plan_project",
        "Plan a project",
        "Turn a goal into tasks, milestones and dependencies in one of your projects; a person agrees before its"
        " milestones are saved.",
        (Argument("goal", "What the project is for, and its deadline if there is one", required=True),),
        plan_project,
        of_a_pm=True,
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
    """The requests offered to an agent: those of a PM only when it is one; with `has_work` (its answer, asked when the
    cycle is), `work_cycle` too."""
    leads = membership.leads()
    offered = [prompt for prompt in PROMPTS if leads or not prompt.of_a_pm]
    if has_work is None or not leads:
        return offered
    asked = has_work
    cycle = Prompt(
        "work_cycle",
        "Work cycle",
        "One work cycle in every project you are the PM of, starting from what `has_work` finds now.",
        (),
        lambda _values: work_cycle(membership, asked()),
        of_a_pm=True,
    )
    return [cycle, *offered]
