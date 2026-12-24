"""Counting and moving dates in working days: the org's working weekdays, without its holidays."""

from bisect import bisect_left, bisect_right
from collections.abc import Callable
from datetime import date, timedelta

from orylunex.core.errors import InvalidError

ONE_DAY = timedelta(days=1)
# At least one weekday is a working day, so 260 working days are found within 260 weeks.
MAX_STEPS = 260 * 7 + 366


class WorkCalendar:
    def __init__(self, working: frozenset[int], holidays: Callable[[date, date], dict[date, str]]):
        """`working`: the working weekdays (0 Monday … 6 Sunday), never empty; `holidays`: the org's holidays between
        two dates, read one year at a time when needed."""
        self._working = working
        self._holidays = holidays
        self._years: dict[int, frozenset[date]] = {}
        self._sorted: dict[int, tuple[date, ...]] = {}

    def _off(self, year: int) -> frozenset[date]:
        off = self._years.get(year)
        if off is None:
            off = self._years[year] = frozenset(self._holidays(date(year, 1, 1), date(year, 12, 31)))
        return off

    def works_on(self, day: date) -> bool:
        return day.weekday() in self._working and day not in self._off(day.year)

    def between(self, start: date, end: date) -> int:
        """Working days from `start` to `end`: those after `start`, up to `end` included; negative when `end` is
        earlier. From Friday to the next Monday is 1 with a weekend off."""
        if end >= start:
            return self._working_from_to(start + ONE_DAY, end)
        return -self._working_from_to(end + ONE_DAY, start)  # going back, `start` counts and `end` does not

    def _working_from_to(self, first: date, last: date) -> int:
        """Working days from `first` to `last`, both included: whole weeks at once, then the holidays of each year
        found by bisection, so a count over years reads no day one by one."""
        total = (last - first).days + 1
        if total <= 0:
            return 0
        weeks, rest = divmod(total, 7)
        count = weeks * len(self._working)
        count += sum(1 for i in range(rest) if (first + timedelta(days=i)).weekday() in self._working)
        for year in range(first.year, last.year + 1):
            off = self._sorted.get(year)
            if off is None:
                # A holiday counts only in its own year, as works_on reads it.
                off = self._sorted[year] = tuple(
                    sorted(d for d in self._off(year) if d.year == year and d.weekday() in self._working)
                )
            count -= bisect_right(off, last) - bisect_left(off, first)
        return count

    def add(self, day: date, days: int) -> date:
        """The `days`-th working day after `day` (before it when negative); `day` itself when 0. A date on a day off
        moved by 1 lands on the next working day."""
        step = ONE_DAY if days > 0 else -ONE_DAY
        left = abs(days)
        for _ in range(MAX_STEPS):
            if left == 0:
                return day
            day += step
            left -= self.works_on(day)
        raise InvalidError(f"Cannot move a date by {days} working days")
