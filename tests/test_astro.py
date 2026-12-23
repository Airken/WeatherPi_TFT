"""astro.py: moon phases (Meeus) and day length."""
import datetime

import astro

UTC = datetime.timezone.utc


def test_moon_phases_match_published_times():
    # USNO, January 2024 (UTC)
    expected = [("Last Qtr", (2024, 1, 4, 3, 30)), ("New", (2024, 1, 11, 11, 57)),
                ("1st Qtr", (2024, 1, 18, 3, 53)), ("Full", (2024, 1, 25, 17, 54))]
    got = astro.moon_phases(datetime.datetime(2024, 1, 1, tzinfo=UTC), 4)
    for (t, name), (ename, ymdhm) in zip(got, expected):
        assert name == ename
        assert abs((t - datetime.datetime(*ymdhm, tzinfo=UTC)).total_seconds()) < 5 * 60


def test_moon_phases_are_ordered_and_after_start():
    start = datetime.datetime(2026, 12, 24, tzinfo=UTC)
    got = astro.moon_phases(start, 8)
    times = [t for t, _ in got]
    assert times == sorted(times) and times[0] > start
    assert all(6 < (b - a).days + (b - a).seconds / 86400 < 9 for a, b in zip(times, times[1:]))


def test_day_length_taipei():
    winter = astro.day_length_hours(datetime.date(2026, 12, 21), 25.0)
    summer = astro.day_length_hours(datetime.date(2026, 6, 21), 25.0)
    assert 10.4 < winter < 10.8 and 13.5 < summer < 13.9
    assert astro.day_length_hours(datetime.date(2026, 6, 21), 80) == 24.0
