import datetime as dt
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, TypedDict

DEFAULT_TIMEZONE = "UTC"
WEEK_STARTS = (0, 6)  # Monday, Sunday
MIN_TRASH_RETENTION_DAYS = 7
MAX_TRASH_RETENTION_DAYS = 90
DEFAULT_TRASH_RETENTION_DAYS = 30
ALL_DAYS = frozenset(range(7))  # weekdays, 0 Monday … 6 Sunday (the numbers of schedule rules)
MAX_HOLIDAYS = 100
MAX_HOLIDAY_NAME = 50


def days_to_mask(days: frozenset[int]) -> int:
    """The stored form of a set of weekdays: bit d set when weekday d is in it."""
    return sum(1 << d for d in days)


def mask_to_days(mask: int) -> frozenset[int]:
    return frozenset(d for d in range(7) if mask & (1 << d))


class SettingsPatch(TypedDict, total=False):
    """What an update of the settings may change: only the fields given are."""

    timezone: str
    week_start: int
    trash_retention_days: int
    working_days: frozenset[int]  # the HTTP body gives a list, which the service checks and turns into this


@dataclass
class OrgSettings:
    """The org's settings row. `confirmed_at` is set the first time they are saved."""

    timezone: str = DEFAULT_TIMEZONE
    week_start: int = 0
    trash_retention_days: int = DEFAULT_TRASH_RETENTION_DAYS
    working_days: frozenset[int] = field(default=ALL_DAYS)
    confirmed_at: datetime | None = None
    version: int = 1
    updated_at: datetime | None = None

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timezone": self.timezone,
            "week_start": self.week_start,
            "trash_retention_days": self.trash_retention_days,
            "working_days": sorted(self.working_days),
            "confirmed": self.confirmed,
            "version": self.version,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


@dataclass(frozen=True)
class Holiday:
    """A day off of the org. A yearly one falls on its month and day every year (29/2
    in leap
    years only); its year is the one it was entered in."""

    date: date
    name: str
    yearly: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"date": self.date.isoformat(), "name": self.name, "yearly": self.yearly}

    def falls_in(self, year: int) -> dt.date | None:  # `date` is the field here
        """The day it falls on in `year`, or None (a one-off holiday of another year, 29/2 of a common year)."""
        if not self.yearly:
            return self.date if self.date.year == year else None
        try:
            return self.date.replace(year=year)
        except ValueError:
            return None


def holidays_between(holidays: list[Holiday], start: date, end: date) -> dict[date, str]:
    """The days off from `start` to `end` (both included), yearly holidays expanded: date -> name."""
    days: dict[date, str] = {}
    for year in range(start.year, end.year + 1):
        for holiday in holidays:
            day = holiday.falls_in(year)
            if day is not None and start <= day <= end:
                days.setdefault(day, holiday.name)
    return dict(sorted(days.items()))
