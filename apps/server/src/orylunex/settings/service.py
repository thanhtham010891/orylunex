"""Rules of the org's settings, and the org's date."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Unpack, get_type_hints

from orylunex.core.clock import Clock, OrgTime, utcnow
from orylunex.core.errors import InvalidError, VersionConflictError
from orylunex.core.patch import check_fields
from orylunex.core.repository import unit_of_work
from orylunex.history.repository import EventRepository
from orylunex.schedules.rules import clean_timezone
from orylunex.settings.models import (
    MAX_HOLIDAY_NAME,
    MAX_HOLIDAYS,
    MAX_TRASH_RETENTION_DAYS,
    MIN_TRASH_RETENTION_DAYS,
    WEEK_STARTS,
    Holiday,
    OrgSettings,
    SettingsPatch,
    holidays_between,
)
from orylunex.settings.repository import SettingsRepository

SETTINGS_FIELDS = frozenset(get_type_hints(SettingsPatch))
CHANGED_BY_OTHERS = "The settings were changed by someone else"


def _clean_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidError(f"{name} must be an integer")
    return value


def _clean_working_days(value: object) -> frozenset[int]:
    """1 to 7 distinct weekdays, 0 Monday … 6 Sunday, as a list (or another sequence of integers)."""
    if not isinstance(value, (list, tuple, set, frozenset)):
        raise InvalidError("working_days must be a list of weekdays (0 Monday … 6 Sunday)")
    days = [_clean_int(d, "working_days") for d in value]
    if not days or len(set(days)) != len(days) or any(not 0 <= d <= 6 for d in days):
        raise InvalidError("working_days must list 1 to 7 distinct weekdays from 0 (Monday) to 6 (Sunday)")
    return frozenset(days)


def _clean_holidays(value: object) -> list[Holiday]:
    """At most MAX_HOLIDAYS of {date, name, yearly}; two holidays never fall on the same day, sorted by date."""
    if not isinstance(value, (list, tuple)):
        raise InvalidError("holidays must be a list")
    if len(value) > MAX_HOLIDAYS:
        raise InvalidError(f"At most {MAX_HOLIDAYS} holidays")
    holidays: list[Holiday] = []
    for item in value:
        if not isinstance(item, dict) or set(item) - {"date", "name", "yearly"}:
            raise InvalidError("A holiday has a date, a name and yearly")
        day, name, yearly = item.get("date"), item.get("name"), item.get("yearly", False)
        if isinstance(day, str):
            try:
                day = date.fromisoformat(day)
            except ValueError:
                raise InvalidError(f"Invalid holiday date: {day!r}") from None
        if not isinstance(day, date) or isinstance(day, datetime):
            raise InvalidError("A holiday's date must be a day (YYYY-MM-DD)")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_HOLIDAY_NAME:
            raise InvalidError(f"A holiday's name must be 1 to {MAX_HOLIDAY_NAME} characters")
        if not isinstance(yearly, bool):
            raise InvalidError("A holiday's yearly must be true or false")
        holidays.append(Holiday(date=day, name=name.strip(), yearly=yearly))
    # Same day: same date, or same month and day when one of them is yearly.
    for i, a in enumerate(holidays):
        for b in holidays[:i]:
            if a.date == b.date or (
                (a.yearly or b.yearly) and (a.date.month, a.date.day) == (b.date.month, b.date.day)
            ):
                raise InvalidError(f"Two holidays fall on the same day: {b.name} and {a.name}")
    return sorted(holidays, key=lambda h: (h.date, h.name))


def _to_json(value: object) -> object:
    return sorted(value) if isinstance(value, frozenset) else value


class SettingsService:
    """Reads are cached (one service per database); a write replaces the cached row."""

    def __init__(
        self,
        settings: SettingsRepository,
        events: EventRepository,
        clock: Clock = utcnow,
        clean_statuses: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    ):
        """`clean_statuses` validates a list of default statuses with the rules of a project's statuses
        (from projects, wired in services.py)."""
        self._settings = settings
        self._unit = settings.atomic  # the transaction of each write (unit_of_work)
        self._clean_statuses = clean_statuses
        self._events = events
        self._clock = clock
        # Called in the transaction of a change of the first day of the week, with the new one and the time of the
        # change (wired in services.py). Until it commits, `get` still answers with the one before.
        self.week_start_hooks: list[Callable[[int, datetime], None]] = []
        self._cached: OrgSettings | None = None
        self._holidays: list[Holiday] | None = None

    def _remember(self, saved: OrgSettings, holidays: list[Holiday] | None = None) -> None:
        """Cache what a write stored, once its transaction has committed (Database.on_commit): a write that rolls
        back, even inside a larger one, leaves the cache as it was."""
        self._cached = saved
        if holidays is not None:
            self._holidays = holidays

    def _current(self, expected_version: int | None) -> OrgSettings:
        """The stored settings, refused if the caller read another version of them."""
        current = self._settings.get()
        self._cached = current
        if expected_version is not None and current.version != expected_version:
            raise VersionConflictError(CHANGED_BY_OTHERS, current=current)
        return current

    def _save(
        self,
        write: Callable[[], bool],
        change: dict[str, Any],
        saved: OrgSettings,
        now: datetime,
        holidays: list[Holiday] | None = None,
    ) -> None:
        """Run `write`, which stores only if the version is still the one `_current` read (False otherwise: another
        process wrote meanwhile), record `change`, and cache `saved` once committed."""
        with self._settings.atomic():
            if not write():
                self._cached = self._holidays = None
                raise VersionConflictError(CHANGED_BY_OTHERS, current=self.get())
            self._events.add_for_org("settings_changed", change, now)
        self._settings.on_commit(lambda: self._remember(saved, holidays))

    def refresh(self) -> None:
        """Forget what is cached: for a process that runs next to the web server, which can change the settings."""
        self._cached = self._holidays = None

    def get(self) -> OrgSettings:
        if self._cached is None:
            self._cached = self._settings.get()
        return self._cached

    def timezone(self) -> str:
        return self.get().timezone

    def trash_retention_days(self) -> int:
        return self.get().trash_retention_days

    def working_days(self) -> frozenset[int]:
        return self.get().working_days

    def holidays(self) -> list[Holiday]:
        if self._holidays is None:
            self._holidays = self._settings.holidays()
        return self._holidays

    def holiday_dates(self, start: date, end: date) -> dict[date, str]:
        """The org's days off from `start` to `end` that are holidays, yearly ones expanded: date -> name."""
        return holidays_between(self.holidays(), start, end)

    @unit_of_work
    def set_holidays(self, /, holidays: object, expected_version: int | None = None) -> list[Holiday]:
        """Replace the org's holidays. Bumps the settings' version and records a
        `settings_changed` event; the same list again changes nothing."""
        cleaned = _clean_holidays(holidays)
        current = self._current(expected_version)
        before = self._settings.holidays()
        self._holidays = before
        if sorted(before, key=lambda h: (h.date, h.name)) == cleaned:
            return before
        now = self._clock()
        self._save(
            lambda: self._settings.set_holidays(cleaned, now, expected_version=current.version),
            {"holidays": {"from": [h.to_dict() for h in before], "to": [h.to_dict() for h in cleaned]}},
            replace(current, version=current.version + 1, updated_at=now),
            now,
            holidays=cleaned,
        )
        return cleaned

    def default_statuses(self) -> list[dict[str, Any]]:
        """The statuses new projects start with: {name, color, category, position}."""
        return self._settings.default_statuses()

    @unit_of_work
    def set_default_statuses(
        self, /, statuses: list[dict[str, Any]], expected_version: int | None = None
    ) -> list[dict[str, Any]]:
        """Replace the statuses new projects start with; existing projects keep theirs. Bumps the settings'
        version and records a `settings_changed` event; the same list again changes nothing."""
        if self._clean_statuses is None:
            raise RuntimeError("SettingsService needs clean_statuses to change the default statuses")
        cleaned = self._clean_statuses(statuses)
        current = self._current(expected_version)
        before = self._settings.default_statuses()
        if before == cleaned:
            return before
        now = self._clock()

        def brief(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [{k: s[k] for k in ("name", "color", "category")} for s in items]

        self._save(
            lambda: self._settings.set_default_statuses(cleaned, now, expected_version=current.version),
            {"default_statuses": {"from": brief(before), "to": brief(cleaned)}},
            replace(current, version=current.version + 1, updated_at=now),
            now,
        )
        return cleaned

    def today(self) -> date:
        """The org's date: the current date in the org's time zone."""
        return OrgTime(self._clock, self.timezone).today()

    @unit_of_work
    def update(self, /, expected_version: int | None = None, **changes: Unpack[SettingsPatch]) -> OrgSettings:
        """Change some settings. Saving also confirms them (the "set your time zone" banner goes away), so a save
        that changes nothing still confirms unconfirmed settings; on confirmed ones it is a no-op."""
        check_fields(changes, SETTINGS_FIELDS)
        current = self._current(expected_version)

        cleaned = changes.copy()
        if "timezone" in cleaned:
            cleaned["timezone"] = clean_timezone(cleaned["timezone"])
        if "week_start" in cleaned and _clean_int(cleaned["week_start"], "week_start") not in WEEK_STARTS:
            raise InvalidError("week_start must be 0 (Monday) or 6 (Sunday)")
        if "trash_retention_days" in cleaned:
            days = _clean_int(cleaned["trash_retention_days"], "trash_retention_days")
            if not MIN_TRASH_RETENTION_DAYS <= days <= MAX_TRASH_RETENTION_DAYS:
                raise InvalidError(
                    f"trash_retention_days must be {MIN_TRASH_RETENTION_DAYS} to {MAX_TRASH_RETENTION_DAYS}"
                )

        if "working_days" in cleaned:
            cleaned["working_days"] = _clean_working_days(cleaned["working_days"])

        diff = {
            name: {"from": _to_json(getattr(current, name)), "to": _to_json(value)}
            for name, value in cleaned.items()
            if getattr(current, name) != value
        }
        if not diff and current.confirmed:
            return current
        now = self._clock()
        updated = replace(current, **cleaned, confirmed_at=current.confirmed_at or now, updated_at=now)
        saved = replace(updated, version=current.version + 1)
        self._save(lambda: self._settings.update(updated, expected_version=current.version), diff, saved, now)
        if "week_start" in diff:
            for hook in self.week_start_hooks:
                hook(saved.week_start, now)
        return saved
