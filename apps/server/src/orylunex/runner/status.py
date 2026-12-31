"""What the state says, in lines: for `--status` and the terminal. Pure."""

from collections import Counter
from collections.abc import Sequence
from typing import Any

from orylunex.core.text import in_columns
from orylunex.runner import quota
from orylunex.runner.choose import View, current_milestones, left_by_lead, open_tasks
from orylunex.runner.commits import milestone_branch
from orylunex.runner.orbitfile import Team
from orylunex.runner.state import State


def idle_line(state: State, view: View, questions: int, why: str) -> str:
    """Why nothing runs: what the open tasks wait for. `questions`: those the owner has to answer; `why`: what the use
    of the account forbids."""
    mates, left = {m["id"] for m in view["team"]["teammates"]}, left_by_lead(state.lead, view)
    tasks = open_tasks(view)
    waits = Counter(str(t["waits"]) for t in tasks.values() if t["waits"])
    stuck = sum(1 for i, t in state.tasks.items() if t.stuck is not None and i in tasks)
    parts = [f"{n} for {'an answer' if w == 'question' else 'a ' + w}" for w, n in sorted(waits.items())]
    parts += [f"{stuck} stuck"] * bool(stuck)
    parts += [f"{left} for the lead, whose session ended: mention it in a comment to start it again"] * bool(left)
    parts += [f"{questions} question{'s' * (questions != 1)} of orbit for you"] * bool(questions)
    proposed = view["team"]["waits_person"]
    parts += [f"{proposed} proposal{'s' * (proposed != 1)} for you, in Waiting for you"] * bool(proposed)
    parts += [why] * bool(why)
    merges = len(view["team"]["merges"])
    parts += [f"{merges} to be merged"] * bool(merges)
    worked = current_milestones(state, view)
    later = [
        t
        for m in view["milestones"]
        for t in m["open"]
        if m["id"] not in worked and not t["waits"] and t["assignee"] in mates
    ]
    parts += [f"{len(later)} for an earlier milestone"] * bool(later)
    done = [str(m["id"]) for m in view["milestones"] if _to_propose(m, view)]
    parts += [f"the lead to propose the end of milestone {', '.join(done)}"] * bool(done)
    many = "s" * (len(tasks) != 1)
    return f"nothing runs; {len(tasks)} open task{many}" + (f" ({', '.join(parts)})" if parts else "")


def _to_propose(milestone: dict[str, Any], view: View) -> bool:
    """All its tasks are finished, and its own end is not proposed yet."""
    done = milestone["tasks"] and not milestone["open"]
    return bool(done) and milestone["id"] not in view["team"]["waits_to_end"]


def status_lines(state: State, team: Team, now: float) -> list[str]:
    """What the state says, for `--status` and the terminal: a table of the whole, then one of the tasks."""
    may = quota.allowance(state.quota, team.quota, now)
    whole = [("Project", team.project), ("Repository", str(team.repository))]
    for window, label in (("five_hour", "5 hours"), ("seven_day", "Week")):
        known = state.quota.get(window)
        if known and known["until"] > now:
            whole.append((label, f"{known['used']:.0f} % used"))
    whole += [("Limits", may.why)] * bool(may.why)
    whole += [("For you", title) for title in state.waiting]
    whole += [("Milestones", ", ".join(milestone_branch(m) for m in state.order))] * bool(state.order)
    whole.append(("Lead", f"{len(state.lead.log)} runs, {sum(e['tokens'] for e in state.lead.log)} tokens"))
    tasks = []
    for task_id, task in sorted(state.tasks.items()):
        if not task.log and not task.stuck and all(run.end for run in task.last.values()):
            continue
        minutes = sum(e["minutes"] for e in task.log)
        now_at = [f"{state.name(a)} works on it" for a, r in task.last.items() if not r.end]
        extra = [f"stuck: {task.stuck['reason']}"] if task.stuck else ["closed"] if task.closed else now_at
        tokens = f"{sum(e['tokens'] for e in task.log)} tokens"
        tasks.append((f"Task {task_id}", f"{len(task.log)} runs", f"{minutes:.0f} min", tokens, ", ".join(extra)))
    return [*_table(whole), "", *_table(tasks)] if tasks else _table(whole)


def _table(rows: Sequence[Sequence[str]]) -> list[str]:
    """Each row stays one line: agents wrote some of what is shown."""
    return in_columns([[" ".join(cell.split()) for cell in row] for row in rows]).splitlines()
