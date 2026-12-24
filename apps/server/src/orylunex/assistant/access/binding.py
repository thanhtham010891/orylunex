"""What a tool reaches during one call. The toolbox binds it to the membership read inside the call's transaction and
to the references the input guard resolved; outside a call, a tool reaches nothing."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.refs import Resolved
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.access.writes_view import FileShelf, MemberWrites
from orylunex.assistant.features import Features
from orylunex.assistant.repository import SeenMarks

Later = Callable[[sqlite3.Connection], None]


class Access:
    """One per agent, never shared between agents. Calls run one at a time in the process (assistant/server.py), so
    one binding is live at a time."""

    def __init__(
        self, features: Features, seen: SeenMarks | None = None, left: Callable[[Membership], int] | None = None
    ):
        """`left`: how many changes the agent may still make today."""
        self._f = features
        self.files = FileShelf(features)
        self._seen = seen
        self._left = left
        self._scope: int | None = None
        self._bound: tuple[MemberView, MemberWrites, Resolved] | None = None
        self._later: list[Later] | None = None

    def view_for(self, membership: Membership) -> MemberView:
        return MemberView(self._f, membership)

    @contextmanager
    def bound(self, view: MemberView, resolved: Resolved, scope: int | None = None) -> Iterator[list[Later]]:
        """Within it, the tools reach the agent's projects through `view` and `writes`. Refusals of the services
        name only the tasks of those projects (DependencyService.visible_to). It gives the list of the writes the
        call left for after its answer (`later`). `scope`: the one task the call may write on, if its session has
        one."""
        with self._f.dependencies.visible_to(view.membership.projects):
            later: list[Later] = []
            self._bound, self._later = (view, MemberWrites(self._f, view, scope), resolved), later
            self._scope = scope
            try:
                yield later
            finally:
                self._bound, self._later, self._scope = None, None, None

    def later(self, write: Later) -> None:
        """Run `write` once the call's answer is built and checked, in a short write of its own (Database.try_write);
        lost when that write cannot be made. Only inside a bound call."""
        if self._later is None:
            raise RuntimeError("A tool leaves work for later only while its call runs")
        self._later.append(write)

    @property
    def seen(self) -> SeenMarks:
        if self._seen is None:
            raise RuntimeError("This access keeps no seen marks")
        return self._seen

    @property
    def scope(self) -> int | None:
        """The one task the calling session works on; None: a session of the whole agent."""
        return self._scope

    def changes_left(self) -> int:
        if self._left is None:
            raise RuntimeError("This access counts no changes")
        return self._left(self.membership)

    def _get(self) -> tuple[MemberView, MemberWrites, Resolved]:
        if self._bound is None:
            raise RuntimeError("A tool reaches the data only while its call runs")
        return self._bound

    @property
    def view(self) -> MemberView:
        return self._get()[0]

    @property
    def writes(self) -> MemberWrites:
        return self._get()[1]

    @property
    def resolved(self) -> Resolved:
        return self._get()[2]

    @property
    def membership(self) -> Membership:
        return self._get()[0].membership
