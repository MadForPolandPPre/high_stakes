"""Sunrise and sunset computed offline (NOAA solar equations).

Used when the weather service is unreachable or the date is past the forecast
range, so the daylight check never depends on the network. Accurate to a
couple of minutes, which is plenty for "will I be back before dark?".
"""

from __future__ import annotations

import math
from datetime import date as Date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ROME_TZ = ZoneInfo("Europe/Rome")
_ZENITH = 90.833  # sun's centre 0.833° below the horizon (refraction + disc size)


def _utc_minutes(day: Date, lat: float, lon: float, rising: bool) -> float | None:
    """Minutes after UTC midnight of sunrise/sunset, or None (polar day/night)."""
    n = day.timetuple().tm_yday
    gamma = 2 * math.pi / 365 * (n - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    lat_r = math.radians(lat)
    cos_ha = (math.cos(math.radians(_ZENITH)) / (math.cos(lat_r) * math.cos(decl))
              - math.tan(lat_r) * math.tan(decl))
    if not -1 <= cos_ha <= 1:
        return None
    ha = math.degrees(math.acos(cos_ha))
    if not rising:
        ha = -ha
    return 720 - 4 * (lon + ha) - eqtime


def sun_times(day: Date, lat: float, lon: float, tz: ZoneInfo = ROME_TZ) -> tuple[time, time] | None:
    """(sunrise, sunset) as local clock times, or None near the poles."""
    out = []
    for rising in (True, False):
        minutes = _utc_minutes(day, lat, lon, rising)
        if minutes is None:
            return None
        utc = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(minutes=minutes)
        out.append(utc.astimezone(tz).time().replace(second=0, microsecond=0))
    return out[0], out[1]
