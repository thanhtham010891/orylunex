"""What to start next, from the answer of `/agent/ready`, the state and the clock: fixed rules, no model, no I/O.
`observe` brings the state up to date with an answer, `settle` with the end of a run, `choose` picks. No rule reads the
name of a status: who has a task, and what it waits for, is all there is to know."""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from orylunex.runner.quota import Allowance
from orylunex.runner.state import Last, LeadState, State
from orylunex.runner.team import MODELS, Team

View = dict[str, Any]
"""The last answer of `/agent/ready`, for the whole team."""

LEAD, WORK = "lead", "work"
RETRY_AFTER = (60, 300)
LEAD_RETRY_AFTER = (60, 300, 1800)
BACK, NEW = 0, 1


@dataclass(frozen=True)
class Start:
    agent: str
    kind: str  # LEAD or WORK
    task: int | None = None  # None: the lead
    turn: int = 0
    milestone: int | None = None  # None: its code goes to no milestone, and begins at the base branch
    again: bool = False  # the last run stopped, and what it had to do is still there


@dataclass(frozen=True)
class Running:
    agent: str
    task: int | None


@dataclass(frozen=True)
class Member:
    id: str
    actor: int
    name: str
    model: str


def members(view: View, team: Team) -> dict[str, Member]:
    """Who is in the team now, by agent id: the lead, and the teammates it made."""
    lead = Member(team.lead.id, view["actor"], view["name"], team.lead.model)
    mates = [Member(m["agent"], m["id"], m["name"], m["model"] or "") for m in view["team"]["teammates"]]
    return {m.id: m for m in (lead, *mates)}


def open_tasks(view: View) -> dict[int, dict[str, Any]]:
    """Every unfinished task the answer names, by id."""
    found = {t["id"]: t for m in view["milestones"] for t in m["open"]}
    return found | {t["id"]: t for t in view["loose"]}


def _rows(view: View) -> dict[int, tuple[str, dict[str, Any]]]:
    """The tasks a teammate can work on now, by id, each with whose it is."""
    return {row["id"]: (mate["agent"], row) for mate in view["team"]["teammates"] for row in mate["tasks"]}


# ---------------- what an answer changes ----------------


def observe(state: State, view: View) -> list[int]:
    """Notes what the answer shows, and gives the begun tasks that are finished or trashed. While the project is
    paused, what leaves a list does not count as leaving."""
    if view["paused"]:
        return []
    unfinished, rows = open_tasks(view), _rows(view)
    for task_id, task in state.tasks.items():
        whose, row = rows.get(task_id, ("", None))
        for agent_id, last in task.last.items():
            if last.end and agent_id != whose:
                last.away = True
        if task_id not in unfinished:
            continue
        task.closed, now = False, unfinished[task_id]
        if task.stuck is not None:
            by_a_person = now["person"] > task.stuck["person"]
            if by_a_person or (not task.stuck["only_person"] and _moved(task.stuck, now, row)):
                task.stuck, task.runs, task.installs = None, 0, 0
                task.stuck_at = None if by_a_person else task.stuck_at
                for last in task.last.values():  # tried again, also when the change gave its agent nothing new
                    last.away = True
        if task.waited is not None and _moved(task.waited, now, row):
            task.waited, task.waits_owner = None, False
    lead, pm = state.lead, view["pm"]
    lead.handover = [m for m in lead.handover if m in pm["handover"]]
    # A purge or a restored backup lowers them: what comes from there on is new.
    lead.turn, lead.activity = min(lead.turn, pm["turn"]), min(lead.activity, pm["activity"])
    lead.decided = min(lead.decided, view["team"]["decided"])
    if view["loose_left_out"]:
        return []
    gone = [
        i
        for i, t in state.tasks.items()
        if (t.base or t.log) and not t.closed and i not in unfinished and i not in rows
    ]
    for task_id in gone:
        state.tasks[task_id].closed = True
    return gone


def as_it_is(view: View, task_id: int, turn: int) -> dict[str, Any]:
    """What `_moved` compares with later."""
    now = open_tasks(view).get(task_id, {})
    kept = {"status": now.get("status_name"), "assignee": now.get("assignee"), "person": now.get("person", 0)}
    return kept | {"turn": turn}


def _moved(kept: dict[str, Any], now: dict[str, Any], row: dict[str, Any] | None) -> bool:
    """Whether somebody did something about a task that is stuck, or waits for the owner: another status or assignee,
    something a person did, or something new for who has it."""
    if now["status_name"] != kept["status"] or now["assignee"] != kept["assignee"] or now["person"] > kept["person"]:
        return True
    return row is not None and row["turn"] != kept["turn"]


# ---------------- stuck ----------------


def stick(state: State, view: View, task_id: int, turn: int, reason: str, tip: str, said: str = "") -> None:
    """Nothing more is tried on the task until somebody does something about it. The first time the lead is started for
    it (`told`); stuck once more with its branch still at `tip`, only a person frees it. `said`: what a
    command printed."""
    task = state.task(task_id)
    again = task.stuck_at == tip
    task.stuck = {"reason": reason, "only_person": again, "told": again, "shown": False} | as_it_is(view, task_id, turn)
    if said:
        task.stuck["said"] = said
    task.stuck_at = tip


def stuck_tasks(state: State) -> dict[int, dict[str, Any]]:
    return {i: t.stuck for i, t in state.tasks.items() if t.stuck is not None and not t.closed}


def for_people(state: State) -> list[int]:
    """The stuck tasks that need a person now, each given once: only a person frees them, or the lead was told and
    left them as they are."""
    found = []
    for task_id, stuck in stuck_tasks(state).items():
        if not stuck["shown"] and (stuck["only_person"] or (stuck["told"] and state.lead.end == "done")):
            stuck["shown"] = True
            found.append(task_id)
    return found


def worn_out(
    state: State, team: Team, view: View, running: Collection[int | None], tip_of: Callable[[int], str]
) -> list[Start]:
    """The tasks that had all their runs and are still not finished, now stuck: also those that two teammates hand to
    each other for ever, each of whose runs ends well."""
    found = []
    for task_id, (agent_id, row) in _rows(view).items():
        task = state.tasks.get(task_id)
        if task is None or task.stuck is not None or task_id in running or task.runs < team.limits.runs_per_task:
            continue
        stick(state, view, task_id, row["turn"], f"{task.runs} runs without an end", tip_of(task_id))
        found.append(Start(agent_id, WORK, task_id, row["turn"]))
    return found


# ---------------- what may start ----------------


def is_persons(task: dict[str, Any]) -> bool:
    """Whether the open task is a person's, which no agent works on. An Orylunex from before does not say."""
    return bool(task.get("persons"))


def _held(milestone: dict[str, Any]) -> bool:
    return bool(milestone["open"]) and all(is_persons(t) or t["waits"] == "person" for t in milestone["open"])


def current_milestones(state: State, view: View) -> list[int]:
    """The milestones worked on, the current one first: at most two, the second once every task of the first is
    finished, or when its branch was made already. Those whose branches exist keep their order, whatever their dates.
    One that only people can bring further has nothing to work on, and takes no place."""
    known = {m["id"]: m for m in view["milestones"] if m["tasks"] and not _held(m)}
    ordered = [i for i in state.order if i in known] + [i for i in known if i not in state.order]
    if not ordered:
        return []
    second = ordered[1:2]
    return ordered[:1] + [i for i in second if i in state.order or not known[ordered[0]]["open"]]


def _is_due(last: Last | None, turn: int, now: float) -> bool:
    if last is None:
        return True
    if not last.end:
        return False
    if last.turn != turn or last.away:
        return True
    return last.end in ("cut", "again") and now >= last.after


def _lead_has_news(last: LeadState, view: View) -> bool:
    pm = view["pm"]
    new = pm["turn"] > last.turn or pm["brief"] != last.brief or view["team"]["decided"] > last.decided
    return new or bool(set(pm["handover"]) - set(last.handover)) or (last.reported and pm["held"] > 0)


def left_by_lead(last: LeadState, view: View) -> int:
    """How much waits for a lead that does not start for it again by itself: its session had it, and ended."""
    held: int = view["pm"]["held"]
    return held if last.end == "done" and last.held_again and not _lead_has_news(last, view) else 0


def _lead_due(state: State, team: Team, view: View, now: float) -> bool:
    last, pm = state.lead, view["pm"]
    if not last.end:
        return False
    if last.end in ("cut", "again"):
        return now >= last.after
    if last.end == "never" or _lead_has_news(last, view) or (pm["held"] and not last.held_again):
        return True
    if any(not s["told"] for s in (*stuck_tasks(state).values(), *state.apart.values())):
        return True
    return bool(pm["activity"] > last.activity and now - last.at >= team.limits.pm_every_minutes * 60)


def begun_open(state: State, view: View) -> int:
    """The begun tasks that are still to be done by the team: what holds back new work. Not those that wait for a
    person: stuck, in a person's hands, or for their end to be agreed."""
    unfinished, to_end = open_tasks(view), view["team"]["waits_to_end"]
    ours = {view["actor"], *(m["id"] for m in view["team"]["teammates"])}
    return sum(
        1
        for i, t in state.tasks.items()
        if (t.runs or t.log)
        and i in unfinished
        and unfinished[i]["waits"] is None
        and unfinished[i]["assignee"] in ours
        and i not in to_end
        and not t.waits_owner
        and t.stuck is None
    )


def candidates(state: State, view: View, now: float) -> list[tuple[tuple[int, int, int], Start]]:
    """Every task with something to do, whatever the places left, each with its rank: finishing before starting."""
    worked = current_milestones(state, view)
    found = []
    for mate in view["team"]["teammates"]:
        if mate["model"] not in MODELS:
            continue
        for place, row in enumerate(mate["tasks"]):
            task, home = state.tasks.get(row["id"]), row["milestone"]
            if task is not None and (task.stuck is not None or task.waits_owner):
                continue
            last = task.last.get(mate["agent"]) if task is not None else None
            if not _is_due(last, row["turn"], now) or (home is not None and home not in worked):
                continue
            begun = task is not None and bool(task.runs or task.log)
            again = last is not None and last.end == "again" and last.turn == row["turn"]
            start = Start(mate["agent"], WORK, row["id"], row["turn"], home, again)
            first = len(worked) if home is None else worked.index(home)
            found.append(((BACK if begun else NEW, first, place), start))
    return sorted(found, key=lambda f: f[0])


def choose(
    state: State,
    team: Team,
    view: View,
    running: list[Running],
    may: Allowance,
    now: float,
    aside: Collection[tuple[str, int | None]] = (),
    held: Collection[int] = (),
) -> list[Start]:
    """What starts now, in order. The caller still checks the branches and the owner's agreements of each: one it
    cannot start leaves its place to nobody until the next round, and is then given `aside` for a while: its agent and
    task. `held`: the tasks whose last work is not committed or reported yet."""
    if view["paused"] or view["changes_left"] <= 0 or not may.start or state.service.get("after", 0) > now:
        return []
    single = may.single or bool(state.service)
    chosen: list[Start] = []
    if (
        (team.lead.id, None) not in aside
        and not any(r.task is None for r in running)
        and not (single and running)
        and _lead_due(state, team, view, now)
    ):
        chosen.append(Start(team.lead.id, LEAD, again=_same_as_before(state.lead, view)))
    working = {r.task for r in running if r.task is not None}
    begun = begun_open(state, view)
    for (kind, _, _), start in candidates(state, view, now):
        full = len(running) + len(chosen) >= 1 if single else len(working) >= team.limits.sessions
        if full:
            break
        if (start.agent, start.task) in aside or start.task is None or start.task in working or start.task in held:
            continue
        if kind == NEW:
            if not may.new_work or begun >= team.limits.unfinished_tasks:
                continue
            begun += 1
        chosen.append(start)
        working.add(start.task)
    return chosen


# ---------------- a run begins, and ends ----------------


def _same_as_before(last: LeadState, view: View) -> bool:
    """Whether the lead starts only for what its last session left."""
    return last.end == "done" and view["pm"]["held"] > 0 and not _lead_has_news(last, view)


def begin(state: State, start: Start, view: View, now: float) -> None:
    """Notes the start of a run: what it begins with is what it is held to have worked on."""
    if start.task is None:
        pm, last = view["pm"], state.lead
        last.held_again = _same_as_before(last, view)
        last.turn, last.activity, last.brief = pm["turn"], pm["activity"], pm["brief"]
        last.decided, last.handover, last.at, last.end = view["team"]["decided"], list(pm["handover"]), now, ""
        last.reported = False
        for told in (*stuck_tasks(state).values(), *state.apart.values()):
            told["told"] = True
        return
    task = state.task(start.task)
    before = task.last.get(start.agent)
    tries = before.tries if before and before.turn == start.turn and not before.away else 0
    task.waited, task.leftover = None, ""
    task.last[start.agent] = Last(start.turn, tries=tries)
    task.runs += 1
    task.milestone = start.milestone


def settle(state: State, team: Team, start: Start, end: str, view: View | None, now: float, tip: str = "") -> str:
    """After a run ended: `end` is "ok" (by itself, or at its limit of time or turns), "cut" (from outside: counts
    against nothing), "asked" (it was told to stop, and did: the same), "install" (to install a package) or "error".
    `view`: the answer of Orylunex since, None if it gave none; `tip`: that of the task's branch. Says what comes next,
    for the log."""
    if start.task is None:
        return _settle_lead(state, end, view, now)
    task = state.task(start.task)
    last = task.last[start.agent]
    if end == "cut" or view is None:
        last.end, last.after, last.install = "cut", now, end == "install"
        task.runs = max(0, task.runs - 1)
        return "goes on later"
    whose, row = _rows(view).get(start.task, ("", None))
    if row is None or whose != start.agent or row["turn"] != last.turn:
        last.end, last.tries, last.away = "done", 0, whose != start.agent
        return "handed over" if last.away else "ended, and something new came: it goes on"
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
        return _stick(state, start, view, last, f"{task.runs} runs without an end", tip)
    last.tries += 1
    if end == "error":
        if last.tries > len(RETRY_AFTER):
            return _stick(state, start, view, last, "its session keeps failing", tip)
        last.end, last.after = "again", now + RETRY_AFTER[last.tries - 1]
        return "failed, tried again later"
    if last.tries > 1:
        return _stick(state, start, view, last, "its session stops before handing over", tip)
    last.end, last.after = "again", now
    return "stopped before handing over, once more"


def _stick(state: State, start: Start, view: View, last: Last, reason: str, tip: str) -> str:
    last.end, last.tries = "done", 0
    stick(state, view, start.task or 0, last.turn, reason, tip)  # a note the run took is nothing new either
    return f"stuck: {reason}"


def _settle_lead(state: State, end: str, view: View | None, now: float) -> str:
    lead = state.lead
    if end == "error":
        lead.end, lead.after = "again", now + LEAD_RETRY_AFTER[min(lead.tries, len(LEAD_RETRY_AFTER) - 1)]
        lead.tries += 1
        return "stuck: its sessions keep failing, tried again later" if lead.tries == 2 else "failed, tried again later"
    lead.tries = 0
    cut = end in ("cut", "asked")
    lead.end, lead.after = ("cut" if cut else "done"), now
    if not cut and view is not None and (left := left_by_lead(lead, view)):
        return f"stuck: {left} things still wait for it"
    return "goes on later" if cut else "ended"
