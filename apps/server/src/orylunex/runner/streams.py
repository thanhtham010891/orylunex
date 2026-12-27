"""The stream of the team, followed in a thread of its own: it only rings the runner's queue."""

import time
from collections.abc import Callable
from queue import Queue

from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError


def follow(
    client: Client, project: str, asked: Callable[[], str], events: Queue[tuple[str, str]], longest: int
) -> None:
    """Until Orylunex refuses the lead. `asked` is the cursor of its last answer, where the stream begins."""
    after, wait = "", 1
    while True:
        after = after or asked()
        if after:
            try:
                events.put(("open", ""))
                for cursor in client.rings(project, after):
                    after, wait = cursor, 1
                    events.put(("ring", ""))
            except RefusedError:
                events.put(("closed", ""))
                events.put(("ring", ""))  # the next question finds it out
                return
            except (UnavailableError, NotFoundError, PausedError):
                pass
            events.put(("closed", ""))
            wait = min(wait * 2, longest)
        time.sleep(wait)
