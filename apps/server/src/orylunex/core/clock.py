from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

Clock = Callable[[], datetime]
"""Returns the current time. Services take one so tests can control time."""

ZoneSource = Callable[[], str]
"""Returns the IANA time zone of the org (its settings), read when a date is needed."""


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class OrgTime:
    """The time as the org reads it: the clock, in the time zone of its settings. Built once (services.py), and given
    to every service that needs the org's date, so that they all agree on the day."""

    clock: Clock
    zone: ZoneSource

    def date_at(self, instant: datetime) -> date:
        """The org's date at `instant`."""
        return instant.astimezone(ZoneInfo(self.zone())).date()

    def today(self) -> date:
        return self.date_at(self.clock())

    def start_of(self, day: date) -> datetime:
        """The instant the org's `day` begins, in UTC as instants are stored."""
        return datetime.combine(day, time(), ZoneInfo(self.zone())).astimezone(UTC)
