"""Record REAL Open-Meteo forecasts for every trip (and every day of a trek) into fixtures/recorded/.

Run it on the morning of the demo (needs internet):
    python scripts/record_fixtures.py        (on Windows: double-click record_forecast.bat)

These recordings are used:
- in DEMO_MODE, instead of the synthetic weather in fixtures/weather/;
- on the hosted site, when the live weather service refuses or fails (e.g. HTTP 429),
  clearly labelled "recorded forecast (date)".
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from highstakes.trips import load_trips, weather_points  # noqa: E402
from highstakes.weather import RECORDED_DIR, _http_get_json, build_url, location_key  # noqa: E402


def main() -> None:
    RECORDED_DIR.mkdir(parents=True, exist_ok=True)
    ok = failed = 0
    seen: set[str] = set()
    for trip in load_trips():
        for lat, lon, elev in weather_points(trip):
            key = location_key(lat, lon, elev)
            if key in seen:
                continue
            seen.add(key)
            try:
                data = _http_get_json(build_url(lat, lon, elev))
            except Exception as exc:
                print(f"FAILED {trip.id} ({lat:.3f}, {lon:.3f}): {exc}")
                failed += 1
                continue
            data["_recorded_at"] = time.strftime("%Y-%m-%d %H:%M")
            data["_trip_id"] = trip.id
            (RECORDED_DIR / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")
            print(f"ok     {trip.id} ({lat:.3f}, {lon:.3f})")
            ok += 1
            time.sleep(0.3)  # be polite to the free API
    print(f"\nRecorded {ok} weather points, {failed} failed. Files in {RECORDED_DIR}")


if __name__ == "__main__":
    main()
