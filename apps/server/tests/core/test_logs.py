"""The server's logs: uvicorn's access log leaves the query string out,
and the app's own loggers are printed with their name."""

import io
import logging
import logging.config
from contextlib import contextmanager

import pytest

from orylunex import config
from orylunex.core.logs import MAX_FRAMES, log_config, places

CONFIGURED = ("uvicorn", "uvicorn.access", "uvicorn.error", "orylunex")


@contextmanager
def printing(**options):
    """Applies log_config() as uvicorn does, its handlers printing to two buffers (out, err); then puts the loggers
    back as they were for the other tests."""
    loggers = [logging.getLogger(), *(logging.getLogger(name) for name in CONFIGURED)]
    saved = [(lg, lg.handlers[:], lg.level, lg.propagate, lg.disabled) for lg in loggers]
    out, err = io.StringIO(), io.StringIO()
    config = log_config(**options)
    for handler in config["handlers"].values():
        handler["stream"] = out if handler["stream"] == "ext://sys.stdout" else err
    try:
        logging.config.dictConfig(config)
        yield out, err
    finally:
        for lg, handlers, level, propagate, disabled in saved:
            lg.handlers, lg.propagate, lg.disabled = handlers, propagate, disabled
            lg.setLevel(level)


@pytest.fixture
def printed():
    with printing() as buffers:
        yield buffers


def test_the_access_log_leaves_the_query_string_out(printed):
    out, _ = printed
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:50000", "GET", "/api/tasks?q=salary+review", "1.1", 200
    )
    assert '127.0.0.1:50000 - "GET /api/tasks HTTP/1.1" 200' in out.getvalue()
    assert "salary" not in out.getvalue()


def test_the_apps_loggers_are_printed_with_their_name(printed):
    _, err = printed
    logging.getLogger("orylunex.scheduler").warning("Schedule %s skipped", 7)
    logging.getLogger("orylunex.scheduler").debug("not printed")
    assert "orylunex.scheduler: Schedule 7 skipped" in err.getvalue()
    assert "not printed" not in err.getvalue()


def quoting_error() -> Exception:
    """An error whose message, like that of the one that led to it, quotes a title."""
    try:
        try:
            raise KeyError("Salary review")
        except KeyError as exc:
            raise ValueError("cannot save Salary review") from exc
    except ValueError as exc:
        return exc


@pytest.mark.parametrize("name", ["orylunex.scheduler", "uvicorn.error", "mcp.server.streamable_http"])
def test_an_error_is_printed_by_its_type_and_place_never_its_message(printed, name):
    """The app's loggers, uvicorn's own line of a 500, and a library's, which has no handler of its own."""
    _, err = printed
    logging.getLogger(name).error("It failed", exc_info=quoting_error())
    written = err.getvalue()
    assert "Salary" not in written
    assert written.count("It failed") == 1
    lines = written.splitlines()
    assert lines[1] == "KeyError, raised in:" and lines[3] == "ValueError, raised in:"
    assert all(line.startswith("  core/test_logs.py:") and line.endswith(" quoting_error") for line in lines[2::2])


def test_a_library_that_writes_an_error_into_its_message_shows_its_first_line(printed):
    _, err = printed
    logging.getLogger("asyncio").error("Task exception was never retrieved\nfuture: %r", quoting_error())
    logging.getLogger("orylunex.test").warning("One\nTwo")
    written = err.getvalue()
    hint = "(set ORYLUNEX_FULL_TRACEBACKS=1, or full_tracebacks = true in config.toml, to see the rest)"
    assert f"Task exception was never retrieved {hint}" in written
    assert "Salary" not in written
    assert "One\nTwo" in written


def test_full_tracebacks_show_the_messages():
    with printing(full_tracebacks=True) as (_, err):
        logging.getLogger("uvicorn.error").error("It failed", exc_info=quoting_error())
    assert "ValueError: cannot save Salary review" in err.getvalue()


def test_the_places_of_groups_loops_and_endless_recursions():
    def deeper():
        deeper()

    try:
        deeper()
    except RecursionError as exc:
        assert len(places(exc).splitlines()) == MAX_FRAMES + 1
    one, two = ValueError("Salary"), KeyError("review")
    one.__cause__, two.__cause__ = two, one  # each led to the other: no endless loop
    said = "KeyError, raised in:\nValueError, raised in:"
    assert places(ExceptionGroup("Salary", [one])) == f"ExceptionGroup, raised in:\n{said}"
    assert places(None) == ""


@pytest.mark.parametrize(("raw", "full"), [("", False), ("0", False), ("1", True)])
def test_the_setting_of_full_tracebacks(monkeypatch, raw, full):
    monkeypatch.setenv("ORYLUNEX_FULL_TRACEBACKS", raw)
    assert config.full_tracebacks() is full
    monkeypatch.setenv("ORYLUNEX_FULL_TRACEBACKS", "yes")
    with pytest.raises(ValueError, match="must be 1 or 0"):
        config.full_tracebacks()
