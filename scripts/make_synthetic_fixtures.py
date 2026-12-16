"""Make SYNTHETIC (invented) weather fixtures for every trip, 9–28 Dec 2026.

These exist so the tests and an offline demo work without internet. They are
NOT real forecasts: each file is marked "_synthetic": true and the tools label
the source "demo-fixture (synthetic)". Before the real demo, replace them with
real recordings: python scripts/record_fixtures.py

The invented pattern (useful for testing every rule):
  10 Dec  snowfall above 1200 m      13 Dec  mainly clear (demo day)
  15 Dec  rainy day                  18 Dec  thunderstorms and strong wind
Snow lies on the ground above ~1400 m all month.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from highstakes.sun import sun_times  # noqa: E402
from highstakes.trips import load_trips, weather_points  # noqa: E402
from highstakes.weather import FIXTURE_DIR, location_key  # noqa: E402

START, END = date(2026, 12, 9), date(2026, 12, 28)

# Per day at sea level: (WMO code, t_min, t_max, rain prob %, rain mm, gusts km/h, freezing level m)
PATTERN = {
    date(2026, 12, 9): (3, 5, 12, 30, 1.0, 30, 1500),
    date(2026, 12, 10): (73, 3, 9, 90, 12.0, 45, 900),
    date(2026, 12, 11): (2, 2, 11, 20, 0.0, 30, 1100),
    date(2026, 12, 12): (0, 2, 12, 5, 0.0, 20, 1300),
    date(2026, 12, 13): (1, 4, 13, 10, 0.0, 25, 1300),
    date(2026, 12, 14): (2, 6, 14, 20, 0.0, 40, 1500),
    date(2026, 12, 15): (63, 8, 12, 85, 14.0, 45, 1200),
    date(2026, 12, 16): (80, 7, 13, 60, 4.0, 35, 1400),
    date(2026, 12, 17): (3, 6, 12, 20, 0.0, 25, 1600),
    date(2026, 12, 18): (95, 9, 16, 70, 18.0, 70, 1800),
}
QUIET = [(1, 3, 13, 10, 0.0, 20, 1500), (2, 5, 14, 15, 0.0, 30, 1600)]


def day_values(d: date, elev: float) -> dict:
    code, tmin, tmax, prob, mm, gust, fl = PATTERN.get(d, QUIET[d.day % 2])
    lapse = 6.5 * elev / 1000  # temperature drops ~6.5 °C per km
    snowing = mm > 0 and elev > fl
    return {
        "code": 73 if snowing and code in (61, 63, 65, 80) else code,
        "tmin": round(tmin - lapse, 1), "tmax": round(tmax - lapse, 1),
        "prob": prob, "mm": mm, "gust": gust + round(10 * elev / 1000),
        "snow_cm": round(mm * 0.8, 1) if snowing else 0.0,
        "fl": fl, "depth_m": round(max(0.0, (elev - 1400) / 1000), 2),
    }


def points() -> list[tuple[str, float, float, float]]:
    """(trip_id, lat, lon, elevation) for every weather point: one per trip, one per day for treks."""
    out, seen = [], set()
    for trip in load_trips():
        for lat, lon, elev in weather_points(trip):
            key = location_key(lat, lon, elev)
            if key not in seen:
                seen.add(key)
                out.append((trip.id, lat, lon, elev))
    return out


def build(trip_id: str, lat: float, lon: float, elev: float) -> dict:
    days = [START + timedelta(n) for n in range((END - START).days + 1)]
    daily = {k: [] for k in ["time", "weather_code", "temperature_2m_max", "temperature_2m_min",
                             "precipitation_sum", "precipitation_probability_max", "snowfall_sum",
                             "wind_gusts_10m_max", "sunrise", "sunset"]}
    hourly = {"time": [], "freezing_level_height": [], "snow_depth": []}
    for d in days:
        v = day_values(d, elev)
        rise, sset = sun_times(d, lat, lon)
        daily["time"].append(d.isoformat())
        daily["weather_code"].append(v["code"])
        daily["temperature_2m_max"].append(v["tmax"])
        daily["temperature_2m_min"].append(v["tmin"])
        daily["precipitation_sum"].append(v["mm"])
        daily["precipitation_probability_max"].append(v["prob"])
        daily["snowfall_sum"].append(v["snow_cm"])
        daily["wind_gusts_10m_max"].append(v["gust"])
        daily["sunrise"].append(f"{d.isoformat()}T{rise.strftime('%H:%M')}")
        daily["sunset"].append(f"{d.isoformat()}T{sset.strftime('%H:%M')}")
        for h in range(24):
            hourly["time"].append(f"{d.isoformat()}T{h:02d}:00")
            hourly["freezing_level_height"].append(v["fl"])
            hourly["snow_depth"].append(v["depth_m"])
    return {
        "_synthetic": True,
        "_note": "INVENTED weather for tests/offline demo. Replace with scripts/record_fixtures.py.",
        "_trip_id": trip_id,
        "latitude": lat, "longitude": lon, "elevation": elev,
        "timezone": "Europe/Rome",
        "daily_units": {"temperature_2m_max": "°C", "precipitation_sum": "mm", "snowfall_sum": "cm",
                        "wind_gusts_10m_max": "km/h", "precipitation_probability_max": "%"},
        "daily": daily,
        "hourly_units": {"freezing_level_height": "m", "snow_depth": "m"},
        "hourly": hourly,
    }


def main() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    pts = points()
    wanted = {f"{location_key(lat, lon, elev)}.json" for _, lat, lon, elev in pts}
    for old in FIXTURE_DIR.glob("*.json"):  # drop synthetic files for coordinates that changed
        if old.name not in wanted and json.loads(old.read_text(encoding="utf-8")).get("_synthetic"):
            old.unlink()
            print(f"removed {old.name} (no trip uses it any more)")
    for trip_id, lat, lon, elev in pts:
        path = FIXTURE_DIR / f"{location_key(lat, lon, elev)}.json"
        if path.exists() and not json.loads(path.read_text(encoding="utf-8")).get("_synthetic"):
            print(f"skip   {trip_id} (real recording present)")
            continue
        path.write_text(json.dumps(build(trip_id, lat, lon, elev)), encoding="utf-8")
        print(f"wrote  {trip_id} ({lat:.3f}, {lon:.3f}, {elev:.0f} m)")


if __name__ == "__main__":
    main()
