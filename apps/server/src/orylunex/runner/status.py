"""Why nothing runs, in a line. Pure."""

import time
from collections import Counter
from typing import Any

from orylunex.runner.choose import View, current_milestones, is_persons, left_by_lead, open_tasks
from orylunex.runner.state import State


def idle_line(state: State, view: View, why: str, now: float) -> str:
    """Why nothing runs: what the open tasks wait for. `why`: what the use of the account forbids."""
    mates, left = {m["id"] for m in view["team"]["teammates"]}, left_by_lead(state.lead, view)
    tasks = open_tasks(view)
    waits = Counter(str(t["waits"]) for t in tasks.values() if t["waits"] and not is_persons(t))
    theirs = sum(1 for t in tasks.values() if is_persons(t))
    stuck = sum(1 for i, t in state.tasks.items() if t.stuck is not None and i in tasks)
    parts = ["all the changes of the day are made, and the agents go on tomorrow"] * (view["changes_left"] <= 0)
    if (after := state.service.get("after", 0)) > now:
        parts.append(f"Claude does not answer, tried again at {time.strftime('%H:%M', time.localtime(after))}")
    parts += [f"{n} for {'an answer' if w == 'question' else 'a ' + w}" for w, n in sorted(waits.items())]
    parts += [f"{theirs} of people"] * bool(theirs)
    parts += [f"{stuck} stuck"] * bool(stuck)
    parts += [f"{left} for the PM, whose session ended: mention it in a comment to start it again"] * bool(left)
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
    parts += [f"the PM to propose the end of milestone {', '.join(done)}"] * bool(done)
    many = "s" * (len(tasks) != 1)
    return f"nothing runs; {len(tasks)} open task{many}" + (f" ({', '.join(parts)})" if parts else "")


def _to_propose(milestone: dict[str, Any], view: View) -> bool:
    """All its tasks are finished, and its own end is not proposed yet."""
    done = milestone["tasks"] and not milestone["open"]
    return bool(done) and milestone["id"] not in view["team"]["waits_to_end"]
