"""The tools by name, and what every call goes through: strict input, one transaction (a read one for a reading tool),
the membership read again inside it, the three barriers (assistant/access), and errors written for the assistant.
It knows nothing of MCP (assistant/server.py does)."""

import json
import logging
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, NoReturn

from pydantic import ValidationError

from orylunex.assistant.access import refs
from orylunex.assistant.access.binding import Access, Later
from orylunex.assistant.access.egress import EgressGuard
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.errors import (
    GENERIC,
    NOT_IN_SESSION,
    UPGRADED,
    FinalError,
    MissingError,
    RefusedError,
    ToolError,
    UpgradedError,
)
from orylunex.assistant.ledger import ChangeLedger
from orylunex.core.busy import is_busy
from orylunex.core.db import Database
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError, VersionConflictError
from orylunex.core.http import StrictBody

log = logging.getLogger("orylunex.assistant")

__all__ = ["RolledBack", "Tool", "ToolError", "Toolbox", "about"]


class RolledBack(Exception):
    """Ends a trial: its transaction is undone, and `result` is the answer."""

    def __init__(self, result: dict[str, Any]):
        super().__init__()
        self.result = result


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
    internal: bool = False  # asked by a route of its own (assistant/agent_routes.py): no agent sees or calls it


SESSION_WRITES = frozenset({"update_tasks", "add_comment", "attach_text", "ask_human"})
NOT_FOR_A_SESSION = frozenset({"my_work", "has_work"})
"""They tell of every task of the agent, and `my_work` marks what its other sessions have not read as seen."""


def in_session(tool: Tool[Any]) -> bool:
    """Whether a session that works on one task has this tool."""
    return tool.name in SESSION_WRITES if tool.writes else tool.name not in NOT_FOR_A_SESSION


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
        ledger: ChangeLedger,
    ):
        """`refresh` forgets what the services keep in memory, as the web server may have changed it.
        `membership_now` reads the agent's memberships, inside each call's transaction; `ledger` counts its
        changes of the day, per token."""
        self._db = db
        self._refresh = refresh
        every = {tool.name: tool for tool in tools}
        self.tools = {name: tool for name, tool in every.items() if not tool.internal}
        self._internal = {name: tool for name, tool in every.items() if tool.internal}
        missing = [t.name for t in every.values() if t.writes and t.changes is None]
        if missing:
            raise ValueError(f"A tool that writes says how many changes a call makes: {', '.join(missing)}")
        self._access = access
        self._membership_now = membership_now
        self._ledger = ledger

    def call(self, name: str, arguments: dict[str, Any], *, scope: int | None = None, internal: bool = False) -> str:
        """The answer of a tool as JSON text, or a ToolError. `scope`: the one task the calling session works on.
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
            result = self._run(tool, data, scope)
        except FinalError:
            raise
        except ToolError as exc:
            text = f"Nothing was changed. {exc}" if tool.writes else str(exc)
            kind = next((k for k in (RefusedError, MissingError) if isinstance(exc, k)), ToolError)
            raise kind(text) from None
        except sqlite3.OperationalError as exc:
            if is_busy(exc):  # the web server held the lock for longer than the wait
                raise ToolError("Orylunex is busy and nothing was done. Try again in a moment.") from None
            self._unexpected(name, exc)
        except Exception as exc:
            self._unexpected(name, exc)
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"))

    @property
    def db(self) -> Database:
        return self._db

    def _run(self, tool: Tool[Any], data: StrictBody, scope: int | None) -> dict[str, Any]:
        self._refresh()
        if not tool.writes:
            with self._db.snapshot():  # the membership and the data, read in one state
                result, later = self._inside(tool, data, scope)
        else:
            try:
                # All or nothing; the checks of the services, and those of the membership, are inside the transaction.
                with tool.around(data) if tool.around else nullcontext(), self._db.transaction():
                    result, later = self._inside(tool, data, scope)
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

    def _inside(self, tool: Tool[Any], data: StrictBody, scope: int | None) -> tuple[dict[str, Any], list[Later]]:
        """The call, inside its transaction: the membership read now, the input checked against it, the tool, and
        its answer or its refusal checked before it leaves."""
        if not self._db.up_to_date:
            raise UpgradedError(UPGRADED)
        membership = self._membership_now()
        view = self._access.view_for(membership)
        egress = EgressGuard(membership, view.lookup)
        named = refs.input_numbers(data)
        try:
            resolved = refs.check(tool.name, tool.writes, data, membership, view.lookup)
            with self._access.bound(view, resolved, scope) as later:
                try:
                    result = tool.run(data)
                except RolledBack as trial:
                    egress.result(tool.name, trial.result)  # before the trial is undone: its tasks exist until then
                    raise
            if tool.writes and tool.changes is not None:
                # After the tool, in its transaction: a refused call, and a trial, never count; this refusal undoes
                # the call.
                self._ledger.take(membership.agent.id, membership.agent.token_generation, tool.changes(data))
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
