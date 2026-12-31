"""What people write on a task while a session works on it goes to that session."""

from collections.abc import Iterable

from orylunex.runner import asking
from orylunex.runner.choose import View
from orylunex.runner.runs import Live
from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError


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
