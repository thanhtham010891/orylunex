"""The stream of one agent, followed in a thread of its own: it only rings the runner's queue."""

import time
from collections.abc import Callable
from queue import Queue

from orylunex.runner.server import Client, NotFoundError, RefusedError, UnavailableError


def follow(
    client: Client, project: str, agent_id: str, asked: Callable[[], str], events: Queue[tuple[str, str]], longest: int
) -> None:
    """Until Orylunex refuses the agent. `asked` is the cursor of its last answer, where the stream begins."""
    after, wait = "", 1
    while True:
        after = after or asked()
        if after:
            try:
                events.put(("open", agent_id))
                for cursor in client.rings(project, after):
                    after, wait = cursor, 1
                    events.put(("ring", agent_id))
            except RefusedError:
                events.put(("closed", agent_id))
                events.put(("ring", agent_id))  # the next question finds it out
                return
            except (UnavailableError, NotFoundError):
                pass
            events.put(("closed", agent_id))
            wait = min(wait * 2, longest)
        time.sleep(wait)
