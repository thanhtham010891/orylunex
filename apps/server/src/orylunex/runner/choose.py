"""What to start next, from the answers of `/agent/ready`, the state and the clock: fixed rules, no model, no I/O.
`observe` brings the state up to date with an answer, `settle` with the end of a run, `choose` picks."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from orylunex.runner.orbitfile import Team, TeamAgent
from orylunex.runner.quota import Allowance
from orylunex.runner.state import Last, PmState, State, TaskState

Answers = Mapping[str, dict[str, Any]]
"""By agent id: its last answer of `/agent/ready`."""

RETRY_AFTER = (60, 300)
PM_RETRY_AFTER = (60, 300, 1800)
ORDER = {"merge": 0, "back": 1, "test": 2, "review": 3, "new": 4}


@dataclass(frozen=True)
class Start:
    agent: str
    step: str
    task: int | None = None  # None: the PM
    turn: int = 0
    milestone: int | None = None
    again: bool = False  # the last run on this work stopped before handing over


@dataclass(frozen=True)
class Running:
    agent: str
    step: str
    task: int | None


def step_of(team: Team, agent: TeamAgent, status: str | None) -> str:
    """What an agent does with a task it holds, from what it is for and the task's status."""
    if status == team.merge_status and team.merges(agent):
        return "merge"
    return agent.does


def project_view(answers: Answers) -> dict[str, Any] | None:
    """An answer that tells the state of the project: any agent's, as the milestones are the same in all."""
    return next(iter(answers.values()), None)


def without_merge_status(team: Team, answers: Answers) -> str:
    """What to say when the project has no status to merge any more, else empty: a tested task would never be merged,
    and go round. Looked for in every answer, as each may be older than the others: a lead's from before would take a
    merge for a review."""
    status = team.merge_status
    statuses = next((a["statuses"] for a in answers.values() if status not in a["statuses"]), None)
    if statuses is None:
        return ""
    return (
        f"{team.project} has no status {status!r} in progress any more, only {', '.join(statuses)}: nothing new starts."
        " Give the status its name back, or stop the team, change merge_status in the orbit file and start it again"
    )


def open_tasks(answer: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Every unfinished task the answer names, by id."""
    found = {t["id"]: t for m in answer["milestones"] for t in m["open"]}
    return found | {t["id"]: t for t in answer["loose"]}


def observe(state: State, team: Team, answers: Answers) -> list[int]:
    """Notes what the answers show, and gives the begun tasks that are finished or trashed. While the project is
    paused, what leaves a list does not count as leaving."""
    view = project_view(answers)
    if view is None or view["paused"]:
        return []
    for milestone in view["milestones"]:
        if milestone["tasks"] and not milestone["open"] and milestone["id"] not in state.handed:
            state.handed.append(milestone["id"])
    unfinished = open_tasks(view)
    for task_id in unfinished:
        if task_id in state.tasks:
            state.tasks[task_id].closed = False
    for agent_id, answer in answers.items():
        listed = {t["id"]: t for t in answer["tasks"]}
        for task_id, task in state.tasks.items():
            last = task.last.get(agent_id)
            if last is not None and task_id not in listed and last.end:
                last.away = True
            if task.stuck is not None and task_id in unfinished and _moved(task.stuck, unfinished[task_id], listed):
                task.stuck, task.runs, task.installs, task.asked_commit = None, 0, 0, False
                for run in task.last.values():  # tried again, also when the change gave its agent nothing new
                    run.away = True
            if task.waited is not None and task_id in unfinished and _moved(task.waited, unfinished[task_id], listed):
                task.waited, task.waits_owner = None, False
    pm = answers.get(team.pm.id, {}).get("pm")
    if pm is not None:
        state.pm.handover = [m for m in state.pm.handover if m in pm["handover"]]
        # A purge or a restored backup lowers them: what comes from there on is new.
        state.pm.turn, state.pm.activity = min(state.pm.turn, pm["turn"]), min(state.pm.activity, pm["activity"])
    if view["loose_left_out"]:
        return []
    listed_somewhere = {t["id"] for a in answers.values() for t in a["tasks"]}
    gone = [
        i
        for i, t in state.tasks.items()
        if (t.base or t.log) and not t.closed and i not in unfinished and i not in listed_somewhere
    ]
    for task_id in gone:
        state.tasks[task_id].closed = True
    return gone


def as_it_is(answer: dict[str, Any], task_id: int, turn: int) -> dict[str, Any]:
    """What `_moved` compares with later."""
    now = open_tasks(answer).get(task_id, {})
    return {"status": now.get("status_name"), "assignee": now.get("assignee"), "turn": turn}


def _moved(stuck: dict[str, Any], now: dict[str, Any], listed: dict[int, dict[str, Any]]) -> bool:
    """Whether a person did something about a task that is stuck, or waits for the owner: another status or assignee,
    or something new on it."""
    if now["status_name"] != stuck["status"] or now["assignee"] != stuck["assignee"]:
        return True
    here = listed.get(now["id"])
    return here is not None and here["turn"] != stuck["turn"]


def stick(state: State, task_id: int, answer: dict[str, Any], turn: int, reason: str) -> None:
    """Nothing more is tried on the task until somebody does something about it."""
    state.task(task_id).stuck = {"reason": reason} | as_it_is(answer, task_id, turn)


def worn_out(state: State, team: Team, answers: Answers, running: Collection[int | None]) -> list[Start]:
    """The tasks that had all their runs and are still not finished, now stuck: also those that two agents hand to
    each other for ever, each of whose runs ends well."""
    found = []
    for agent_id, answer in answers.items():
        for row in answer["tasks"]:
            task = state.tasks.get(row["id"])
            if task is None or task.stuck is not None or row["id"] in running:
                continue
            if task.runs >= team.limits.runs_per_task:
                stick(state, row["id"], answer, row["turn"], f"{task.runs} runs without an end")
                step = step_of(team, team.agent(agent_id), row["status_name"])
                found.append(Start(agent_id, step, row["id"], row["turn"]))
    return found


def current_milestones(state: State, view: dict[str, Any]) -> list[int]:
    """The milestones worked on, the current one first: at most two, the second once every task of the first is
    finished or when its branch was made already. Those whose branches exist keep their order, whatever their dates."""
    known = {m["id"]: m for m in view["milestones"] if m["tasks"]}
    ordered = [i for i in state.order if i in known] + [i for i in known if i not in state.order]
    if not ordered:
        return []
    second = ordered[1:2]
    return ordered[:1] + [i for i in second if i in state.order or not known[ordered[0]]["open"]]


def home_of(state: State, view: dict[str, Any], task: TaskState | None, milestone: int | None) -> int | None:
    """The milestone whose branch a task goes into: its own, the one it already went into, or for a task without
    one the first that was not handed over yet. None: it waits."""
    worked = current_milestones(state, view)
    if milestone is not None:  # one that the view leaves out comes after those it shows
        return milestone if milestone in worked else None
    if task is not None and task.milestone in worked:
        return task.milestone
    return next((m for m in worked if m not in state.handed), None)


def _is_due(last: Last | None, turn: int, step: str, now: float) -> bool:
    if last is None:
        return True
    if not last.end:
        return False
    if (last.turn, last.step) != (turn, step) or last.away:
        return True
    return last.end in ("cut", "again") and now >= last.after


def _pm_has_news(last: PmState, pm: dict[str, Any]) -> bool:
    new = pm["turn"] > last.turn or pm["brief"] != last.brief
    return new or bool(set(pm["handover"]) - set(last.handover))


def left_by_pm(last: PmState, pm: dict[str, Any]) -> int:
    """How much waits for a PM that does not start for it again by itself: its session had it, and ended."""
    return pm["held"] if last.end == "done" and last.held_again and not _pm_has_news(last, pm) else 0


def _pm_due(state: State, team: Team, answer: dict[str, Any], now: float) -> bool:
    last, pm = state.pm, answer["pm"]
    if not last.end:
        return False
    if last.end in ("cut", "again"):
        return now >= last.after
    if last.end == "never" or _pm_has_news(last, pm) or (pm["held"] and not last.held_again):
        return True
    return pm["activity"] > last.activity and now - last.at >= team.limits.pm_every_minutes * 60


def begun_open(state: State, answers: Answers) -> int:
    """The begun tasks that wait for nobody: what holds back new work. Not those that wait for a person: stuck, or in a
    person's hands."""
    view = project_view(answers)
    unfinished = open_tasks(view) if view else {}
    ours = {a["actor"] for a in answers.values()}
    return sum(
        1
        for i, t in state.tasks.items()
        if (t.runs or t.log)
        and i in unfinished
        and unfinished[i]["waits"] is None
        and unfinished[i]["assignee"] in ours
        and not t.waits_owner
        and t.stuck is None
    )


def candidates(state: State, team: Team, answers: Answers, now: float) -> list[tuple[tuple[int, int, int], Start]]:
    """Every task with something to do, whatever the places left, each with its rank: finishing before starting."""
    view = project_view(answers)
    if view is None:
        return []
    worked = current_milestones(state, view)
    found = []
    for agent in team.agents:
        answer = answers.get(agent.id)
        if answer is None or agent.does == "plan" or answer["changes_left"] <= 0:
            continue
        for place, row in enumerate(answer["tasks"]):
            task = state.tasks.get(row["id"])
            step = step_of(team, agent, row["status_name"])
            if task is not None and (task.stuck is not None or task.waits_owner):
                continue
            last = task.last.get(agent.id) if task is not None else None
            if not _is_due(last, row["turn"], step, now):
                continue
            home = home_of(state, view, task, row["milestone"])
            if home is None:
                continue
            begun = task is not None and bool(task.runs or task.log)
            kind = step if step != "develop" else ("back" if begun else "new")
            again = last is not None and last.end == "again" and (last.turn, last.step) == (row["turn"], step)
            start = Start(agent.id, step, row["id"], row["turn"], home, again)
            found.append(((ORDER[kind], worked.index(home), place), start))
    return sorted(found, key=lambda f: f[0])


def choose(
    state: State,
    team: Team,
    answers: Answers,
    running: list[Running],
    may: Allowance,
    now: float,
    aside: Collection[tuple[str, str, int | None]] = (),
) -> list[Start]:
    """What starts now, in order. The caller still checks the branches and the owner's agreements of each: one it
    cannot start leaves its place to nobody until the next round, and is then given `aside` for a while: its agent,
    step and task."""
    view = project_view(answers)
    if view is None or view["paused"] or not may.start or state.service.get("after", 0) > now:
        return []
    single = may.single or bool(state.service)
    chosen: list[Start] = []
    pm = answers.get(team.pm.id)
    if (
        pm is not None
        and pm["changes_left"] > 0
        and (team.pm.id, "plan", None) not in aside
        and not any(r.task is None for r in running)
        and not (single and running)
        and _pm_due(state, team, pm, now)
    ):
        chosen.append(Start(team.pm.id, "plan"))
    working = {r.task for r in running if r.task is not None}
    merging = any(r.step == "merge" for r in running)
    begun = begun_open(state, answers)
    for (kind, _, _), start in candidates(state, team, answers, now):
        full = len(running) + len(chosen) >= 1 if single else len(working) >= team.limits.sessions
        if full:
            break
        if (start.agent, start.step, start.task) in aside:
            continue
        if start.task is None or start.task in working or (start.step == "merge" and merging):
            continue
        if kind == ORDER["new"]:
            if not may.new_work or begun >= team.limits.unfinished_tasks:
                continue
            begun += 1
        chosen.append(start)
        working.add(start.task)
        merging = merging or start.step == "merge"
    return chosen


def begin(state: State, start: Start, answers: Answers, now: float) -> None:
    """Notes the start of a run: what it begins with is what it is held to have worked on."""
    if start.task is None:
        pm, last = answers[start.agent]["pm"], state.pm
        same = (pm["turn"], pm["brief"]) == (last.turn, last.brief) and set(pm["handover"]) <= set(last.handover)
        last.held_again = same and last.end == "done" and pm["held"] > 0
        last.turn, last.activity, last.brief = pm["turn"], pm["activity"], pm["brief"]
        last.handover, last.at, last.end = list(pm["handover"]), now, ""
        return
    task = state.task(start.task)
    before = task.last.get(start.agent)
    tries = before.tries if before and (before.turn, before.step) == (start.turn, start.step) and not before.away else 0
    task.waited = None
    task.last[start.agent] = Last(start.turn, start.step, tries=tries)
    task.runs += 1
    task.milestone = start.milestone


def settle(state: State, team: Team, start: Start, end: str, answer: dict[str, Any] | None, now: float) -> str:
    """After a run ended: `end` is "ok" (by itself, or at its limit of time or turns), "cut" (from outside: counts
    against nothing), "asked" (it was told to stop, and did: the same), "install" (to install a package) or "error".
    `answer`: that of its agent since, None if Orylunex gave none. Says what comes next, for the terminal."""
    if start.task is None:
        return _settle_pm(state, end, now)
    task = state.task(start.task)
    last = task.last[start.agent]
    if end == "cut" or answer is None:
        last.end, last.after, last.install = "cut", now, end == "install"
        task.runs = max(0, task.runs - 1)
        return "goes on later"
    row = next((t for t in answer["tasks"] if t["id"] == start.task), None)
    if row and last.step == "merge" and row["turn"] == last.turn and team.merge_status not in answer["statuses"]:
        # Its status was renamed meanwhile, which hands nothing over: the merge is still to do, once the name is back.
        last.end, last.after, last.install = "cut", now, end == "install"
        task.runs = max(0, task.runs - 1)
        return "goes on once the project has its status to merge again"
    step = step_of(team, team.agent(start.agent), row["status_name"]) if row else ""
    if row is None or (row["turn"], step) != (last.turn, last.step):
        last.end, last.tries, last.away = "done", 0, row is None
        return "handed over" if row is None or step != last.step else "ended, and something new came: it goes on"
    if end == "asked":
        last.end, last.after = "cut", now
        task.runs = max(0, task.runs - 1)
        return "goes on later"
    if end == "install" and task.installs < 5:
        task.installs += 1
        task.runs = max(0, task.runs - 1)
        last.end, last.after, last.install = "cut", now, True
        return "goes on once the packages are installed"
    if task.runs >= team.limits.runs_per_task:
        return _stick(state, start, answer, last, f"{task.runs} runs without an end")
    last.tries += 1
    if end == "error":
        if last.tries > len(RETRY_AFTER):
            return _stick(state, start, answer, last, "its session keeps failing")
        last.end, last.after = "again", now + RETRY_AFTER[last.tries - 1]
        return "failed, tried again later"
    if last.tries > 1:
        return _stick(state, start, answer, last, "its session stops before handing over")
    last.end, last.after = "again", now
    return "stopped before handing over, once more"


def _stick(state: State, start: Start, answer: dict[str, Any], last: Last, reason: str) -> str:
    last.end, last.tries = "done", 0
    stick(state, start.task or 0, answer, last.turn, reason)  # a note the run took is nothing new either
    return f"stuck: {reason}"


def _settle_pm(state: State, end: str, now: float) -> str:
    pm = state.pm
    if end == "error":
        pm.end, pm.after = "again", now + PM_RETRY_AFTER[min(pm.tries, len(PM_RETRY_AFTER) - 1)]
        pm.tries += 1
        return "failed, tried again later"
    pm.tries = 0
    cut = end in ("cut", "asked")
    pm.end, pm.after = ("cut" if cut else "done"), now
    return "goes on later" if cut else "ended"
