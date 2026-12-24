"""What the state says, in lines: for `--status` and the terminal. Pure."""

from collections import Counter
from typing import Any

from orylunex.runner import quota
from orylunex.runner.choose import current_milestones, home_of, left_by_pm, open_tasks
from orylunex.runner.git import milestone_branch
from orylunex.runner.orbitfile import Team
from orylunex.runner.state import State


def idle_line(state: State, view: dict[str, Any], questions: int, why: str, pm: dict[str, Any]) -> str:
    """Why nothing runs: what the open tasks wait for. `questions`: those the owner has to answer; `why`: what the use
    of the account forbids; `pm`: the last answer of the PM, whose own tasks need no milestone."""
    its_actor, left = pm.get("actor"), left_by_pm(state.pm, pm["pm"]) if "pm" in pm else 0
    tasks = open_tasks(view)
    waits = Counter(str(t["waits"]) for t in tasks.values() if t["waits"])
    stuck = sum(1 for i, t in state.tasks.items() if t.stuck is not None and i in tasks)
    parts = [f"{n} for {'an answer' if w == 'question' else 'a ' + w}" for w, n in sorted(waits.items())]
    parts += [f"{stuck} stuck"] * bool(stuck)
    parts += [f"{left} for the PM, whose session ended: mention it in a comment to start it again"] * bool(left)
    parts += [f"{questions} questions here for you"] * bool(questions)
    parts += [why] * bool(why)
    homeless = [
        t
        for t in view["loose"]
        if t["assignee"] not in (None, its_actor) and home_of(state, view, state.tasks.get(t["id"]), None) is None
    ]
    parts += [f"{len(homeless)} tasks have no milestone to go into"] * bool(homeless)
    worked = current_milestones(state, view)
    later = [
        t
        for m in view["milestones"]
        for t in m["open"]
        if m["id"] not in worked and not t["waits"] and t["assignee"] not in (None, its_actor)
    ]
    parts += [f"{len(later)} for an earlier milestone"] * bool(later)
    done = [str(m["id"]) for m in view["milestones"] if m["tasks"] and not m["open"]]
    parts += [f"your answer in Orylunex on milestone {', '.join(done)}, once its PM asked"] * bool(done)
    return f"nothing runs; {len(tasks)} open tasks" + (f" ({', '.join(parts)})" if parts else "")


def status_lines(state: State, team: Team, now: float) -> list[str]:
    """What the state says, for `--status` and the terminal."""
    names = {a.id: a.name for a in team.agents}
    may = quota.allowance(state.quota, team.quota, now)
    lines = [f"Project {team.project}, {team.repository}"]
    for window, label in (("five_hour", "5 hours"), ("seven_day", "week")):
        known = state.quota.get(window)
        if known and known["until"] > now:
            lines.append(f"{label}: {known['used']:.0f} % used")
    lines += [may.why] * bool(may.why)
    lines += [f"For you: {title}" for title in state.waiting]
    lines += [f"Milestones, in order: {', '.join(milestone_branch(m) for m in state.order)}"] * bool(state.order)
    for task_id, task in sorted(state.tasks.items()):
        if not task.log and not task.stuck and all(run.end for run in task.last.values()):
            continue
        tokens = sum(e["tokens"] for e in task.log)
        minutes = sum(e["minutes"] for e in task.log)
        now_at = [f"{names.get(a, a)} works on it: {r.step}" for a, r in task.last.items() if not r.end]
        extra = [f"stuck: {task.stuck['reason']}"] if task.stuck else ["closed"] if task.closed else now_at
        lines.append(
            f"task {task_id}: {len(task.log)} runs, {minutes:.0f} min, {tokens} tokens"
            + "".join(f", {e}" for e in extra)
        )
    tokens = sum(e["tokens"] for e in state.pm.log)
    lines.append(f"PM: {len(state.pm.log)} runs, {tokens} tokens")
    return lines
