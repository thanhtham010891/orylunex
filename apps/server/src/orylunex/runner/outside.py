"""What is around a runner: who lets its sessions start, the repository its copy follows, and who is told what it does
(managed.py). Here every hook does nothing."""

from typing import TYPE_CHECKING

from orylunex.runner.gate import Gate

if TYPE_CHECKING:
    from orylunex.runner.loop import Runner


class Outside:
    gate: Gate | None = None

    def before_a_round(self) -> None:
        """May raise TeamEndsError, or KeyboardInterrupt to stop."""

    def after_a_round(self, runner: "Runner") -> None: ...

    def heard(self, runner: "Runner", kind: str, value: str) -> bool:
        """Takes something from the queue of the runner that is not of Orylunex."""
        return False

    def milestone_finished(self) -> None: ...

    def is_reading(self) -> bool:
        """Whether the base branch is being read: what is said of it now may be over."""
        return False

    def stopping(self, runner: "Runner") -> None:
        """The sessions are told to end now."""

    def stopped(self) -> None:
        """They are gone."""
