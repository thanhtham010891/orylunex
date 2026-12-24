"""How much the team may start, from what Claude Code last said of the account's windows. The account is the owner's
own: the brakes leave the rest to them. Pure."""

from dataclasses import dataclass
from typing import Any

from orylunex.runner.orbitfile import QuotaLimits

FIVE_HOURS, WEEK = 5 * 3600, 7 * 24 * 3600
UNKNOWN_WAIT = 30 * 60


@dataclass(frozen=True)
class Allowance:
    start: bool = True  # anything at all
    new_work: bool = True
    single: bool = False  # one session in all, the PM's included
    why: str = ""


def read_event(info: dict[str, Any], now: float) -> dict[str, Any]:
    """The two windows of a `rate_limit_event`, as {"five_hour": {"used", "until", "at"}, "seven_day": …}: percents
    and instants, `at` that of the event; a window it does not give is left out."""
    windows = info.get("unifiedWindows")
    found: dict[str, Any] = {}
    for name in ("five_hour", "seven_day"):
        window = windows.get(name) if isinstance(windows, dict) else None
        if not isinstance(window, dict):
            continue
        used, until = window.get("utilization"), window.get("resetsAt")
        if isinstance(used, int | float) and isinstance(until, int | float):
            found[name] = {"used": used * 100, "until": until, "at": now}
    return found


def note(quota: dict[str, Any], windows: dict[str, Any]) -> None:
    """Keeps the newest figures of each window: sessions side by side each know those of their own last answer."""
    for name, window in dict(windows).items():
        if window.get("at", 0) >= quota.get(name, {}).get("at", 0):
            quota[name] = window


def limited(quota: dict[str, Any], info: dict[str, Any] | None, now: float) -> None:
    """A run was stopped by the limit: nothing starts until the window it named begins again."""
    until = (info or {}).get("resetsAt")
    known = until if isinstance(until, int | float) and until > now else now + UNKNOWN_WAIT
    quota["stopped_until"] = max(known, quota.get("stopped_until", 0))  # another run may have named a later one


def allowance(quota: dict[str, Any], limits: QuotaLimits, now: float) -> Allowance:
    if quota.get("stopped_until", 0) > now:
        return Allowance(False, False, True, "the usage limit was reached")
    five, week = (_known(quota.get(name), now) for name in ("five_hour", "seven_day"))
    if five is not None and five["used"] >= limits.stop_from:
        return Allowance(False, False, True, f"{five['used']:.0f} % of the 5 hours is used")
    if week is not None and week["used"] >= limits.week_stop_from:
        return Allowance(False, False, True, f"{week['used']:.0f} % of the week is used")
    new_work = five is None or five["used"] < limits.no_new_work_from
    if five is None or week is None:
        return Allowance(True, new_work, True, "the use of the account is not known yet")
    gone = 100 * (1 - (week["until"] - now) / WEEK)
    if week["used"] > gone + limits.week_ahead:
        return Allowance(True, new_work, True, f"{week['used']:.0f} % of the week is used, {gone:.0f} % of it is gone")
    return Allowance(True, new_work, False, "" if new_work else f"{five['used']:.0f} % of the 5 hours is used")


def _known(window: dict[str, Any] | None, now: float) -> dict[str, Any] | None:
    """The figures of a window that has not started again since."""
    return window if window is not None and window["until"] > now else None
