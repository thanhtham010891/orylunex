"""Who is acting: the signed-in person of a request, or the scheduler. The services do not learn about HTTP: the gate
(accounts/gate.py) and the scheduler's jobs (services.py) set it around their work, and the few places that record who
made a change read it."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

Via = Literal["assistant", "scheduler"]
"""What a change was made through, when it was neither the web UI nor the command line. It says how, not by whom:
`EventActor` says by whom."""

EventActor = dict[str, Any]
"""Who made a change: {"id", "name", "kind"} of an actor (actors.models.actor_ref)."""

FIRST_ADMIN = "(SELECT MIN(id) FROM actors WHERE kind = 'human')"
"""SQL: the id of the person made by migration 5. What was recorded without an author, before people signed in, reads
as theirs."""


@dataclass(frozen=True)
class Acting:
    actor: EventActor | None = None
    via: Via | None = None


_current: ContextVar[Acting | None] = ContextVar("orylunex_acting", default=None)


@contextmanager
def acting(actor: EventActor | None = None, via: Via | None = None) -> Iterator[None]:
    """The code of the block, and the threads it starts with a copy of this context (FastAPI runs sync routes that
    way), acts as `actor`, through `via`."""
    token = _current.set(Acting(actor, via))
    try:
        yield
    finally:
        _current.reset(token)


def current() -> Acting | None:
    """Who is acting now; None outside every `acting` (the command line, an agent's services, which name theirs)."""
    return _current.get()
