"""What people do on a task while a session works on it goes to that session: what they write, and that they took it."""

from collections.abc import Iterable
from contextlib import suppress

from orylunex.runner import asking
from orylunex.runner.choose import View, open_tasks
from orylunex.runner.runs import COMMIT_AND_STOP, Live, Runs
from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError

TAKEN_GRACE = 120
TAKEN = "Task {task} is no longer yours: a person took it. Say on it, in one comment, what you did and what is left."
BACK_AGAIN = "Task {task} is yours again: go on with it."


def pass_notes(view: View, lives: Iterable[Live], client: Client, asked: asking.Asking) -> None:
    rows = {t["id"]: t["turn"] for m in view["team"]["teammates"] for t in m["tasks"]}
    for live in lives:
        task_id, turn, now = live.start.task, rows.get(live.start.task or 0, 0), asked.steady()
        if task_id is None or live.commits_only or now < max(asked.not_before, live.notes_after):
            continue
        after = max(live.start.turn, live.inbox.last)
        if turn <= after or live.asked_for == turn:
            continue
        try:
            live.inbox.add(client.notes(task_id, after))
            live.asked_for = turn
        except (NotFoundError, RefusedError, PausedError):
            live.asked_for = turn
        except UnavailableError:  # only this waits: whether Orylunex answers at all, `ask` finds out
            live.notes_after = asked.steady() + asking.ASK_EVERY
        except OSError:
            return


def end_taken(view: View, runs: Runs, now: float) -> None:
    """The session of a task that no agent of the team has any more commits and stops: what it does there is refused.
    One that does not stop is ended after a while. When the task comes back meanwhile, it goes on."""
    ours, unfinished = {view["actor"], *(m["id"] for m in view["team"]["teammates"])}, open_tasks(view)
    for live in runs.live:
        task = unfinished.get(live.start.task or 0)
        if task is None or live.commits_only:
            continue
        if task["assignee"] in ours:
            if live.taken:
                _tell(live, BACK_AGAIN.format(task=live.start.task))
                live.to_stop, live.taken = view["paused"], 0
        elif not live.taken:
            _tell(live, f"{TAKEN.format(task=live.start.task)} {COMMIT_AND_STOP}")
            live.to_stop, live.taken = True, now
            name = runs.state.name(live.start.agent)
            runs.owner.say("a person took the task: its session ends", who=name, task=live.start.task)
        elif now - live.taken > TAKEN_GRACE:
            runs.stop(live, "cut")


def _tell(live: Live, text: str) -> None:
    with suppress(OSError):  # one that is to stop is ended a little later anyway
        live.inbox.put(0, text)
