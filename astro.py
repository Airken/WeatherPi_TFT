"""Small astronomy helpers for the Sun & Moon panel (pure functions, no app state).

* ``moon_phases(after, count)`` - next principal moon phases (new, first quarter, full,
  last quarter) from Meeus, "Astronomical Algorithms", chapter 49 (without the small
  planetary terms: accurate to a few minutes, plenty for a date display).
* ``day_length_hours(date, lat)`` - approximate day length (for the yearly chart).
* ``sun_times`` / ``moon_times`` - sunrise etc. via the optional ``astral`` package.
"""
from __future__ import annotations

import datetime
import math

PHASES = ("New", "1st Qtr", "Full", "Last Qtr")
UNIX_EPOCH_JD = 2440587.5
DELTA_T = 69 / 86400          # TT - UT around 2020-2030, in days


def _phase_jde(k: float) -> float:
    """Julian Ephemeris Day of the phase with (fractional) lunation number k."""
    q = round((k % 1) * 4) % 4
    T = k / 1236.85
    jde = (2451550.09766 + 29.530588861 * k + 0.00015437 * T ** 2
           - 0.000000150 * T ** 3 + 0.00000000073 * T ** 4)
    E = 1 - 0.002516 * T - 0.0000074 * T ** 2
    rad = math.radians
    M = rad(2.5534 + 29.10535670 * k - 0.0000014 * T ** 2 - 0.00000011 * T ** 3)
    Mp = rad(201.5643 + 385.81693528 * k + 0.0107582 * T ** 2 + 0.00001238 * T ** 3
             - 0.000000058 * T ** 4)
    F = rad(160.7108 + 390.67050284 * k - 0.0016118 * T ** 2 - 0.00000227 * T ** 3
            + 0.000000011 * T ** 4)
    Om = rad(124.7746 - 1.56375588 * k + 0.0020672 * T ** 2 + 0.00000215 * T ** 3)
    s = math.sin
    if q in (0, 2):
        c = (-0.40720, 0.17241, 0.01608, 0.01039, 0.00739, -0.00514, 0.00208) if q == 0 else \
            (-0.40614, 0.17302, 0.01614, 0.01043, 0.00734, -0.00515, 0.00209)
        jde += (c[0] * s(Mp) + c[1] * E * s(M) + c[2] * s(2 * Mp) + c[3] * s(2 * F)
                + c[4] * E * s(Mp - M) + c[5] * E * s(Mp + M) + c[6] * E * E * s(2 * M)
                - 0.00111 * s(Mp - 2 * F) - 0.00057 * s(Mp + 2 * F) + 0.00056 * E * s(2 * Mp + M)
                - 0.00042 * s(3 * Mp) + 0.00042 * E * s(M + 2 * F) + 0.00038 * E * s(M - 2 * F)
                - 0.00024 * E * s(2 * Mp - M) - 0.00017 * s(Om))
    else:
        jde += (-0.62801 * s(Mp) + 0.17172 * E * s(M) - 0.01183 * E * s(Mp + M)
                + 0.00862 * s(2 * Mp) + 0.00804 * s(2 * F) + 0.00454 * E * s(Mp - M)
                + 0.00204 * E * E * s(2 * M) - 0.00180 * s(Mp - 2 * F) - 0.00070 * s(Mp + 2 * F)
                - 0.00040 * s(3 * Mp) - 0.00034 * E * s(2 * Mp - M) + 0.00032 * E * s(M + 2 * F)
                + 0.00032 * E * s(M - 2 * F) - 0.00028 * E * E * s(Mp + 2 * M)
                + 0.00027 * E * s(2 * Mp + M) - 0.00017 * s(Om))
        c = math.cos
        w = (0.00306 - 0.00038 * E * c(M) + 0.00026 * c(Mp) - 0.00002 * c(Mp - M)
             + 0.00002 * c(Mp + M) + 0.00002 * c(2 * F))
        jde += w if q == 1 else -w
    return jde


def moon_phases(after: datetime.datetime, count: int = 4) -> list:
    """[(aware UTC datetime, name)] of the next ``count`` principal phases after ``after``."""
    ts = after.timestamp()
    year = 1970 + ts / (365.2425 * 86400)
    k = math.floor((year - 2000) * 12.3685 * 4) / 4 - 0.5
    out = []
    while len(out) < count:
        jd = _phase_jde(k) - DELTA_T
        t = (jd - UNIX_EPOCH_JD) * 86400
        if t > ts:
            out.append((datetime.datetime.fromtimestamp(t, datetime.timezone.utc),
                        PHASES[round((k % 1) * 4) % 4]))
        k += 0.25
    return out


def day_length_hours(d: datetime.date, lat: float) -> float:
    """Approximate time from sunrise to sunset in hours (within a few minutes)."""
    n = d.timetuple().tm_yday
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + n) / 365)
    phi = math.radians(lat)
    cos_w = (math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(decl)) / (math.cos(phi) * math.cos(decl))
    if cos_w <= -1:
        return 24.0
    if cos_w >= 1:
        return 0.0
    return 2 * math.degrees(math.acos(cos_w)) / 15


def _observer(lat, lon):
    from astral import Observer
    return Observer(latitude=lat, longitude=lon)


def sun_times(d: datetime.date, lat: float, lon: float, tz) -> dict:
    """astral's sun(): dawn, sunrise, noon, sunset, dusk (aware datetimes in tz)."""
    from astral.sun import sun
    return sun(_observer(lat, lon), date=d, tzinfo=tz)


def moon_times(d: datetime.date, lat: float, lon: float, tz) -> tuple:
    """(moonrise, moonset) on that date, each None if it does not happen that day."""
    from astral import moon
    obs = _observer(lat, lon)
    out = []
    for fn in (moon.moonrise, moon.moonset):
        try:
            out.append(fn(obs, d, tzinfo=tz))
        except ValueError:
            out.append(None)
    return tuple(out)
