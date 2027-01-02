"""The tools by name, and what every call goes through: strict input, one transaction (a read one for a reading tool),
the membership read again inside it, the three barriers (assistant/access), and errors written for the assistant.
It knows nothing of MCP (assistant/server.py does)."""

import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, NoReturn

from pydantic import ValidationError

from orylunex.assistant.access import refs
from orylunex.assistant.access.binding import Access, Later
from orylunex.assistant.access.effects import Effect
from orylunex.assistant.access.egress import EgressGuard
from orylunex.assistant.access.gate import Gate, Held
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.errors import (
    GENERIC,
    NOT_IN_SESSION,
    UPGRADED,
    FinalError,
    MissingError,
    PausedError,
    RefusedError,
    ToolError,
    UpgradedError,
)
from orylunex.assistant.ledger import ChangeLedger
from orylunex.core.busy import is_busy
from orylunex.core.db import Database
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError, VersionConflictError
from orylunex.core.http import StrictBody
from orylunex.proposals.models import Basis
from orylunex.proposals.service import MergingError

log = logging.getLogger("orylunex.assistant")

__all__ = ["Answer", "Image", "RolledBack", "Tool", "ToolError", "Toolbox", "WithImage", "about"]


class RolledBack(Exception):
    """Ends a trial: its transaction is undone, and `result` is the answer."""

    def __init__(self, result: dict[str, Any]):
        super().__init__()
        self.result = result


@dataclass(frozen=True)
class Image:
    content_type: str
    content: bytes


class WithImage(dict[str, Any]):
    """The answer of a tool that shows an image: its fields are checked and sent as those of any other, the image after
    them."""

    def __init__(self, fields: dict[str, Any], image: Image):
        super().__init__(fields)
        self.image = image


@dataclass(frozen=True)
class Answer:
    text: str  # JSON
    image: Image | None = None


@dataclass(frozen=True)
class Tool[Input: StrictBody]:
    name: str
    description: str
    input: type[Input]
    run: Callable[[Input], dict[str, Any]]
    writes: bool = False
    destructive: bool = False  # for a tool that writes: it can overwrite or remove something (an MCP hint)
    # For a tool that writes, required: how many items the call changes, counted against the daily limit
    # (assistant/ledger.py).
    changes: Callable[[Input], int] | None = None
    # For a tool that writes: what runs around its transaction, before the write lock is taken and after it is let go,
    # such as writing a file and deleting it if the call fails.
    around: Callable[[Input], AbstractContextManager[None]] | None = None
    tries: bool = False  # a reading tool that tries a call and undoes it: it needs the write lock
    # An internal tool that keeps what a runner says (access/records.py): saved, and no change of the agent.
    records: bool = False
    internal: bool = False  # asked by a route of its own (assistant/agent_routes.py): no agent sees or calls it


SESSION_WRITES = frozenset({"update_tasks", "add_comment", "attach_text", "ask_human"})
NOT_FOR_A_SESSION = frozenset({"my_work", "has_work"})
"""They tell of every task of the agent, and `my_work` marks what its other sessions have not read as seen."""


def in_session(tool: Tool[Any]) -> bool:
    """Whether a session that works on one task has this tool."""
    return tool.name in SESSION_WRITES if tool.writes else tool.name not in NOT_FOR_A_SESSION


@dataclass(frozen=True)
class Replay:
    """The call of a proposal, run: its answer, and what it changed."""

    result: dict[str, Any]
    effects: list[Effect]
    basis: Basis


class _Waits(Exception):
    """Undoes a call that has to be agreed first."""

    def __init__(self, held: Held, result: dict[str, Any]):
        super().__init__()
        self.held = held
        self.conflicts = {k: v for k, v in result.items() if k.startswith("conflicts") and v}
        """Of a plan, with how many are left out or elsewhere: its proposer may send it again with better
        dates, before anybody reads it."""


def _by_project(count: int, effects: list[Effect]) -> dict[int, int]:
    """Where the changes of a call count: all in its project; of several projects, each change in its own."""
    where = Counter(e.project_id for e in effects if e.project_id is not None)
    if count and not where:
        raise RuntimeError("A tool that writes says where")
    return dict(where) if len(where) != 1 else dict.fromkeys(where, count)


DOMAIN_ERRORS = (InvalidError, NotFoundError, ConflictError)


def explain(exc: Exception) -> str:
    if isinstance(exc, VersionConflictError):
        return (
            f"{exc}. Its version is now {exc.current.version}: read it again, check that the change still makes"
            " sense, then send it with that version"
        )
    return str(exc)


@contextmanager
def about(item: str) -> Iterator[None]:
    """Names the item of the input a business refusal is about."""
    try:
        yield
    except DOMAIN_ERRORS as exc:
        raise ToolError(f"{item}: {explain(exc)}") from exc


def input_errors(exc: ValidationError) -> str:
    """Each wrong field and why; not its value, and at most ten."""
    errors = exc.errors(include_url=False, include_context=False, include_input=False)
    lines = [f"{'.'.join(str(part) for part in e['loc']) or 'input'}: {e['msg']}" for e in errors[:10]]
    if len(errors) > len(lines):
        lines.append(f"and {len(errors) - len(lines)} more")
    return "Nothing was done. Wrong input:\n" + "\n".join(lines)


class Toolbox:
    """The tools of one agent, built for it alone (assistant/gateway.py). Calls run one at a time in the process."""

    def __init__(
        self,
        db: Database,
        refresh: Callable[[], None],
        tools: Iterable[Tool[Any]],
        *,
        access: Access,
        membership_now: Callable[[], Membership],
        ledger: ChangeLedger | None,
        gate: Gate | None,
    ):
        """`refresh` forgets what the services keep in memory, as the web server may have changed it.
        `membership_now` reads the agent's memberships, inside each call's transaction; `ledger` counts the
        changes of the day, per project; `gate` holds the calls that have to be agreed first. Only an executor has
        neither: what it runs was counted and agreed (assistant/executor.py)."""
        self._db = db
        self._refresh = refresh
        every = {tool.name: tool for tool in tools}
        self.tools = {name: tool for name, tool in every.items() if not tool.internal}
        self._internal = {name: tool for name, tool in every.items() if tool.internal}
        if any(t.records and (t.writes or not t.internal) for t in every.values()):
            raise ValueError("Only an internal tool keeps records")
        missing = [t.name for t in every.values() if t.writes and t.changes is None]
        if missing:
            raise ValueError(f"A tool that writes says how many changes a call makes: {', '.join(missing)}")
        self._access = access
        self._membership_now = membership_now
        self._ledger = ledger
        self._gate = gate

    def call(self, name: str, arguments: dict[str, Any], *, scope: int | None = None, internal: bool = False) -> Answer:
        """The answer of a tool, or a ToolError. `scope`: the one task the calling session works on.
        `internal`: the call is a route's, which reaches the internal tools, and only them."""
        tool = (self._internal if internal else self.tools).get(name)
        if tool is None:
            raise ToolError(f"There is no tool named {name}")
        if scope is not None and not internal and not in_session(tool):
            raise ToolError(NOT_IN_SESSION.format(id=scope, tool=name))
        try:
            data = tool.input.model_validate(arguments)
        except ValidationError as exc:
            raise ToolError(input_errors(exc)) from None
        try:
            result = self._run(tool, data, scope, arguments)
        except FinalError:
            raise
        except ToolError as exc:
            text = f"Nothing was changed. {exc}" if tool.writes else str(exc)
            kind = next((k for k in (RefusedError, MissingError, PausedError) if isinstance(exc, k)), ToolError)
            raise kind(text) from None
        except sqlite3.OperationalError as exc:
            if is_busy(exc):  # the web server held the lock for longer than the wait
                raise ToolError("Orylunex is busy and nothing was done. Try again in a moment.") from None
            self._unexpected(name, exc)
        except Exception as exc:
            self._unexpected(name, exc)
        text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        return Answer(text, result.image if isinstance(result, WithImage) else None)

    @property
    def db(self) -> Database:
        return self._db

    def _run(self, tool: Tool[Any], data: StrictBody, scope: int | None, arguments: dict[str, Any]) -> dict[str, Any]:
        self._refresh()
        if not tool.writes:
            # The membership and the data, read in one state.
            with self._db.transaction() if tool.tries or tool.records else self._db.snapshot():
                result, later = self._inside(tool, data, scope, arguments)
        else:
            try:
                # All or nothing; the checks of the services, and those of the membership, are inside the transaction.
                with tool.around(data) if tool.around else nullcontext(), self._db.transaction():
                    result, later = self._inside(tool, data, scope, arguments)
            except RolledBack as trial:
                return trial.result
        self._after(tool.name, later)
        return result

    def _after(self, name: str, later: list[Later]) -> None:
        """The bookkeeping a call left (Access.later), once its answer is built: each in a short write of its own. One
        that cannot be written is lost, never the answer."""
        for write in later:
            try:
                with self._db.try_write() as conn:
                    if conn is not None:
                        write(conn)
                        continue
                log.info("tool %s: its bookkeeping was not written", name)
            except sqlite3.Error as exc:  # a lock, a project or an agent deleted meanwhile: only its type
                log.info("tool %s: its bookkeeping was not written: %s", name, type(exc).__name__)

    def replay(self, name: str, arguments: dict[str, Any]) -> Replay:
        """Runs the call of a proposal, inside the caller's transaction. A refusal by a rule is a ToolError, but for a
        merge at work (MergingError); any other error is the caller's to pass on."""
        self._refresh()
        tool = self.tools.get(name)
        if tool is None:
            raise ToolError(f"There is no tool named {name}")
        try:
            data = tool.input.model_validate(arguments)
        except ValidationError as exc:
            raise ToolError(input_errors(exc)) from None
        membership = self._membership_now()
        view = self._access.view_for(membership)
        egress, named = EgressGuard(membership, view.lookup), refs.input_numbers(data)
        try:
            resolved = refs.check(name, tool.writes, data, membership, view.lookup)
            with self._access.bound(view, resolved, replaying=True):
                result = tool.run(data)
                effects = self._access.writes.effects.found
                basis = Gate.basis(view, effects)
        except (ToolError, *DOMAIN_ERRORS) as exc:
            merging = exc.__cause__ or exc  # `about` names the item in an error of its own
            if isinstance(merging, MergingError):
                raise merging from None  # over in a minute: the proposal waits on
            text = explain(exc)
            if egress.error(name, text, named) is not text:
                raise RuntimeError(f"The refusal of {name} names something it may not") from None
            if isinstance(exc, ToolError):
                raise
            raise ToolError(text) from None
        return Replay(result, effects, basis)

    def _changes(
        self, tool: Tool[Any], data: StrictBody, view: MemberView, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[int, int]]:
        """Runs a tool that writes: its answer, and how many changes it counts for in each project. A call that has to
        be agreed first is undone and kept as a proposal, which counts as one."""
        try:
            with self._db.transaction():
                result = tool.run(data)
                if self._gate is not None:
                    held = self._gate.judge(view, tool.name, data, self._access.writes.effects.found)
                    if held is not None:
                        raise _Waits(held, result)
                count = tool.changes(data) if tool.changes is not None else 0
                return result, _by_project(count, self._access.writes.effects.found)
        except _Waits as waits:
            held, conflicts = waits.held, waits.conflicts
        call = {name: value for name, value in arguments.items() if name != "why"}
        answer = self._access.propose(tool.name, call, held)
        return answer | conflicts, {held.project_id: 1}

    def _inside(
        self, tool: Tool[Any], data: StrictBody, scope: int | None, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], list[Later]]:
        """The call, inside its transaction: the membership read now, the input checked against it, the tool, and
        its answer or its refusal checked before it leaves."""
        if not self._db.up_to_date:
            raise UpgradedError(UPGRADED)
        membership = self._membership_now()
        view = self._access.view_for(membership, everything=tool.internal, own=scope)
        egress = EgressGuard(membership, view.lookup)
        named = refs.input_numbers(data)
        try:
            resolved = refs.check(tool.name, tool.writes, data, membership, view.lookup)
            with self._access.bound(view, resolved, scope) as later:
                try:
                    if tool.writes:
                        result, changes = self._changes(tool, data, view, arguments)
                    else:
                        result, changes = tool.run(data), {}
                except RolledBack as trial:
                    egress.result(tool.name, trial.result)  # before the trial is undone: its tasks exist until then
                    raise
            if tool.writes and self._ledger is not None:
                # After the tool, in its transaction: a refused call, and a trial, never count; this refusal undoes
                # the call.
                self._ledger.take(changes, membership.code_of)
        except (ToolError, *DOMAIN_ERRORS) as exc:
            text = explain(exc)
            checked = egress.error(tool.name, text, named)
            if checked is not text:
                raise FinalError(checked) from None
            if isinstance(exc, ToolError):
                raise
            raise ToolError(text) from None
        egress.result(tool.name, result)
        return result, later

    def _unexpected(self, name: str, exc: Exception) -> NoReturn:
        """The message of an unknown error can hold user content or a path: only its type is logged."""
        log.error("tool %s failed: %s", name, type(exc).__name__)
        raise FinalError(GENERIC) from None
