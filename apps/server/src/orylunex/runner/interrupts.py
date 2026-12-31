"""An interrupt, Ctrl-C or a Stop from the web, can come between any two steps. A process that was started and is not
known yet would then go on with nobody to end it."""

import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager

STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


@contextmanager
def whole() -> Iterator[None]:
    """What is inside is done to its end: an interrupt that comes meanwhile is raised after it. Only for what is short.
    Not by a mask of signals, which the process that is started would inherit."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    came: list[int] = []
    before = {n: h for n in STOPS if callable(h := signal.getsignal(n))}
    try:
        for number in before:
            signal.signal(number, lambda n, _: came.append(n))
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
        if came:
            before[signal.Signals(came[0])](came[0], None)
