"""The org's date and the start of its days, in the time zone of its settings."""

from datetime import UTC, date, datetime

from orylunex.core.clock import OrgTime


def test_the_orgs_date_follows_its_zone_as_it_is_now():
    zone = ["Asia/Tokyo"]
    org = OrgTime(lambda: datetime(2026, 12, 23, 16, tzinfo=UTC), lambda: zone[0])
    assert org.today() == date(2026, 12, 24)
    zone[0] = "America/New_York"  # the settings change: the next read follows
    assert org.today() == date(2026, 12, 23)


def test_a_day_starts_at_the_orgs_midnight_whatever_the_offset_of_that_day():
    org = OrgTime(lambda: datetime(2026, 12, 23, tzinfo=UTC), lambda: "Europe/Paris")
    assert org.start_of(date(2026, 7, 1)).isoformat() == "2026-06-30T22:00:00+00:00"
    assert org.start_of(date(2026, 12, 1)).isoformat() == "2026-11-30T23:00:00+00:00"
