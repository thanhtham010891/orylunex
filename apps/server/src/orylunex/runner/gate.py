"""Whether a session may start now, when several teams share an account: who manages them says so. The runner stands
still for no answer: without one, it is not now."""

import threading
import time
from collections.abc import Callable

ANSWER_WITHIN = 5


class Gate:
    def __init__(self, ask: Callable[[int], None], give_back: Callable[[], None]):
        """`ask`: for one place, under a number that the answer repeats. `give_back`: one that was given."""
        self.why = ""  # why not, as last answered
        self._ask, self._give_back = ask, give_back
        self._lock = threading.Lock()
        self._number = 0
        self._asked_until: float | None = None  # None: nothing is asked now
        self._given = self._kept = self._wanted = False

    def take(self) -> bool:
        """Takes the place that was given; else asks for one, and it is not now."""
        with self._lock:
            self._wanted = True
            if self._given:
                self._given = self._kept = False
                return True
            if self._asked_until is None or time.monotonic() > self._asked_until:
                self._number += 1
                self._asked_until = time.monotonic() + ANSWER_WITHIN
                self._ask(self._number)
            return False

    def answered(self, number: int, *, yes: bool, why: str = "") -> None:
        """From the thread that reads the answers."""
        with self._lock:
            if number != self._number or self._asked_until is None:  # too late
                if yes:
                    self._give_back()
                return
            self._asked_until, self._given, self.why = None, yes, "" if yes else why

    def give_back(self) -> None:
        """The session is over, or did not start."""
        self._give_back()

    def after_a_round(self) -> None:
        """A place that was given and that nothing took for a whole round is given back."""
        with self._lock:
            if not self._wanted:
                self.why = ""
            self._wanted = False
            if self._given and self._kept:
                self._given = self._kept = False
                self._give_back()
            else:
                self._kept = self._given
