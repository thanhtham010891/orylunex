"""Logging of the servers (logs carry no user content). Uvicorn's own
configuration, with the query string left out of its access log, every error printed by its type and its place, never
its message, and the other loggers (the app's `orylunex.*`, the libraries') printed beside uvicorn's."""

import copy
import logging
import traceback
from pathlib import Path
from typing import Any

from uvicorn.logging import DefaultFormatter

MAX_FRAMES = 60  # of one error: an endless recursion has a thousand
ACCESS_ARGS = 5  # uvicorn's access log: client, method, path with its query string, HTTP version, status


class WithoutQuery(logging.Filter):
    """Leaves the query string out of a line of uvicorn's access log: it can hold what someone searched for."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == ACCESS_ARGS:
            client, method, path, version, status = record.args
            record.args = (client, method, str(path).split("?", 1)[0], version, status)
        return True


def places(error: BaseException | None) -> str:
    """Where an error was raised, as a traceback says it, without what it says: its message can quote a title or a
    name. The errors that led to it come first, as in a traceback; those of a group come after it."""
    parts: list[str] = []
    seen: set[int] = set()

    def add(exc: BaseException | None) -> None:
        if exc is None or id(exc) in seen:
            return
        seen.add(id(exc))
        add(exc.__cause__ if exc.__cause__ is not None or exc.__suppress_context__ else exc.__context__)
        frames = [(f.f_code, line) for f, line in traceback.walk_tb(exc.__traceback__)][-MAX_FRAMES:]
        parts.append(f"{type(exc).__qualname__}, raised in:")
        parts.extend(f"  {'/'.join(Path(c.co_filename).parts[-2:])}:{line} {c.co_name}" for c, line in frames)
        if isinstance(exc, BaseExceptionGroup):
            for one in exc.exceptions:
                add(one)

    add(error)
    return "\n".join(parts)


class PlacesFormatter(DefaultFormatter):
    """Prints the error of a line by `places`, whoever logged it. Of a library's message of several lines, only the
    first: the rest is an error written out (a server that cannot start, a task nobody waited for).

    Not a guarantee for what a library writes itself: a line with the text of an error formatted into it is printed as
    it is. Those known, of uvicorn, say why a server cannot start (an address in use, an app that does not load) or
    what is wrong with the bytes of a connection: nothing of the org's."""

    def format(self, record: logging.LogRecord) -> str:
        first, *rest = record.getMessage().split("\n", 1)
        if rest and record.name.split(".")[0] != "orylunex":
            record = copy.copy(record)
            hint = "set ORYLUNEX_FULL_TRACEBACKS=1, or full_tracebacks = true in config.toml, to see the rest"
            record.msg, record.args = f"{first} ({hint})", ()
        return super().format(record)

    def formatException(self, ei: Any) -> str:
        return places(ei[1])


def log_config(full_tracebacks: bool = False) -> dict[str, Any]:
    """The `log_config` of uvicorn.run. `full_tracebacks`: errors with their messages, for development."""
    from uvicorn.config import LOGGING_CONFIG

    config: dict[str, Any] = copy.deepcopy(LOGGING_CONFIG)
    config["filters"] = {"without_query": {"()": WithoutQuery}}
    config["handlers"]["access"]["filters"] = ["without_query"]
    formatter = DefaultFormatter if full_tracebacks else PlacesFormatter
    config["formatters"]["default"]["()"] = formatter
    config["formatters"]["app"] = {"()": formatter, "fmt": "%(levelprefix)s %(name)s: %(message)s"}
    config["handlers"]["app"] = {"formatter": "app", "class": "logging.StreamHandler", "stream": "ext://sys.stderr"}
    config["loggers"]["orylunex"] = {"handlers": ["app"], "level": "INFO", "propagate": False}
    # The libraries': without a handler, Python prints their warnings and errors itself, tracebacks whole.
    config["root"] = {"handlers": ["app"], "level": "WARNING"}
    return config
