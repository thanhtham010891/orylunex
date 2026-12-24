from datetime import date, datetime
from typing import Any

from orylunex.core.repository import Repository, dt, iso
from orylunex.settings.models import Holiday, OrgSettings, days_to_mask, mask_to_days


class SettingsRepository(Repository):
    """The single `org_settings` row (created by the migration)."""

    def get(self) -> OrgSettings:
        row = self._db.query(
            "SELECT timezone, week_start, trash_retention_days, working_days, confirmed_at, version, updated_at"
            " FROM org_settings WHERE id = 1"
        )[0]
        return OrgSettings(
            timezone=row["timezone"],
            week_start=row["week_start"],
            trash_retention_days=row["trash_retention_days"],
            working_days=mask_to_days(row["working_days"]),
            confirmed_at=dt(row["confirmed_at"]),
            version=row["version"],
            updated_at=dt(row["updated_at"]),
        )

    def update(self, settings: OrgSettings, expected_version: int) -> bool:
        """Write the settings and bump the version, only if the stored version is still `expected_version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE org_settings SET timezone = ?, week_start = ?, trash_retention_days = ?, working_days = ?,"
                " confirmed_at = ?, updated_at = ?, version = version + 1 WHERE id = 1 AND version = ?",
                (
                    settings.timezone,
                    settings.week_start,
                    settings.trash_retention_days,
                    days_to_mask(settings.working_days),
                    iso(settings.confirmed_at),
                    iso(settings.updated_at),
                    expected_version,
                ),
            )
        return cur.rowcount > 0

    def holidays(self) -> list[Holiday]:
        """The org's holidays, by date."""
        return [
            Holiday(date=date.fromisoformat(r["date"]), name=r["name"], yearly=bool(r["yearly"]))
            for r in self._db.query("SELECT date, name, yearly FROM org_holidays ORDER BY date, id")
        ]

    def set_holidays(self, holidays: list[Holiday], updated_at: datetime, expected_version: int) -> bool:
        """Replace the holidays and bump the settings' version, only if it is still `expected_version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE org_settings SET updated_at = ?, version = version + 1 WHERE id = 1 AND version = ?",
                (iso(updated_at), expected_version),
            )
            if cur.rowcount == 0:
                return False
            conn.execute("DELETE FROM org_holidays")
            conn.executemany(
                "INSERT INTO org_holidays (date, name, yearly) VALUES (?, ?, ?)",
                [(h.date.isoformat(), h.name, int(h.yearly)) for h in holidays],
            )
        return True

    def default_statuses(self) -> list[dict[str, Any]]:
        """The statuses new projects start with, in display order: {name, color, category, position}."""
        rows = self._db.query(
            "SELECT name, color, category, position FROM org_default_statuses ORDER BY"
            " CASE category WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 WHEN 'pending' THEN 2 ELSE 3 END, position, id"
        )
        return [dict(r) for r in rows]

    def set_default_statuses(self, statuses: list[dict[str, Any]], updated_at: datetime, expected_version: int) -> bool:
        """Replace the default statuses and bump the settings' version, only if it is still `expected_version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE org_settings SET updated_at = ?, version = version + 1 WHERE id = 1 AND version = ?",
                (iso(updated_at), expected_version),
            )
            if cur.rowcount == 0:
                return False
            conn.execute("DELETE FROM org_default_statuses")
            conn.executemany(
                "INSERT INTO org_default_statuses (name, color, category, position) VALUES (?, ?, ?, ?)",
                [(s["name"], s["color"], s["category"], s["position"]) for s in statuses],
            )
        return True
