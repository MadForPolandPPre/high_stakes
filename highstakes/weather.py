"""Weather from the Open-Meteo forecast API (free, no API key).

- Uses only the standard library (urllib), so there's nothing extra to install.
- Results are cached in memory and on disk (cache/weather/, 1 hour).
- If the service is down, a stale cached copy is used; failing that, the
  weather is reported as unavailable (never guessed).
- DEMO_MODE=1 serves recorded responses from fixtures/weather/ instead of
  calling the API, so a demo works with no internet.
  Record real ones with: python scripts/record_fixtures.py
"""

from __future__ import annotations

import json
import os
import sys
import time as clock
import urllib.parse
import urllib.request
from datetime import date as Date, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from highstakes.sun import ROME_TZ, sun_times

API_URL = "https://api.open-meteo.com/v1/forecast"
DAILY = [
    "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum",
    "precipitation_probability_max", "snowfall_sum", "wind_gusts_10m_max", "sunrise", "sunset",
]
HOURLY = ["freezing_level_height", "snow_depth"]
FORECAST_DAYS = 16
PAST_DAYS = 3
TIMEOUT_S = 8
CACHE_TTL_S = 3600
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "fixtures" / "weather"     # synthetic, for tests and offline demos
RECORDED_DIR = ROOT / "fixtures" / "recorded"   # real forecasts saved by scripts/record_fixtures.py
CACHE_DIR = ROOT / "cache" / "weather"

WMO_LABELS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}
THUNDERSTORM_CODES = {95, 96, 99}

_memory_cache: dict[str, tuple[float, dict]] = {}
_last_failure = 0.0  # after a failure, skip the network for a minute (fast answers when offline)
RETRY_AFTER_S = 60


class WeatherDay(BaseModel):
    available: bool
    reason: str | None = None
    date: str
    label: str | None = None
    weather_code: int | None = None
    temp_min_c: float | None = None
    temp_max_c: float | None = None
    precip_prob_pct: float | None = None
    precip_mm: float | None = None
    wind_gust_kmh: float | None = None
    snowfall_cm: float | None = None
    snowfall_prev3_cm: float | None = None
    snow_depth_cm: float | None = None
    freezing_level_min_m: float | None = None
    sunrise: str | None = None
    sunset: str | None = None
    sun_source: str | None = None  # "forecast" or "computed"
    elevation_m: float | None = None
    source: str | None = None
    attribution: str = ATTRIBUTION

    @property
    def thunderstorm(self) -> bool:
        return self.weather_code in THUNDERSTORM_CODES

    def summary(self) -> str:
        if not self.available:
            return f"No forecast: {self.reason}"
        parts = [self.label or "Weather"]
        if self.temp_min_c is not None and self.temp_max_c is not None:
            parts.append(f"{round(self.temp_min_c)} to {round(self.temp_max_c)} °C")  # round() avoids "-0"
        if self.precip_prob_pct is not None:
            kind = "rain/snow" if (self.temp_max_c is not None and self.temp_max_c <= 2) else "rain"
            parts.append(f"{kind} {self.precip_prob_pct:.0f}%")
        if self.wind_gust_kmh is not None:
            parts.append(f"gusts {self.wind_gust_kmh:.0f} km/h")
        where = f" at {self.elevation_m:.0f} m" if self.elevation_m else ""
        return ", ".join(parts) + where


def demo_mode() -> bool:
    return os.environ.get("DEMO_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


def rome_today() -> Date:
    return datetime.now(ROME_TZ).date()


def location_key(lat: float, lon: float, elevation_m: float | None) -> str:
    elev = "na" if elevation_m is None else str(int(round(elevation_m)))
    return f"{lat:.3f}_{lon:.3f}_{elev}"


def build_url(lat: float, lon: float, elevation_m: float | None) -> str:
    params = {
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
        "daily": ",".join(DAILY), "hourly": ",".join(HOURLY),
        "timezone": "Europe/Rome", "forecast_days": FORECAST_DAYS, "past_days": PAST_DAYS,
        "wind_speed_unit": "kmh",
    }
    if elevation_m is not None:
        params["elevation"] = f"{elevation_m:.0f}"
    return API_URL + "?" + urllib.parse.urlencode(params)


def _http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "HighStakes/0.1 (hackathon trip planner)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_raw(lat: float, lon: float, elevation_m: float | None) -> tuple[dict | None, str, str | None]:
    """Return (raw Open-Meteo response, source label, error message)."""
    key = location_key(lat, lon, elevation_m)

    if demo_mode():
        recorded = _recorded(key)
        if recorded:
            return recorded, f"recorded forecast ({recorded.get('_recorded_at', 'earlier')})", None
        path = FIXTURE_DIR / f"{key}.json"
        if not path.exists():
            return None, "demo-fixture", "no recorded weather for this place (demo mode)"
        data = json.loads(path.read_text(encoding="utf-8"))
        label = "demo-fixture (synthetic)" if data.get("_synthetic") else "demo-fixture (recorded)"
        return data, label, None

    now = clock.time()
    if key in _memory_cache and now - _memory_cache[key][0] < CACHE_TTL_S:
        return _memory_cache[key][1], "open-meteo (cached)", None

    disk = CACHE_DIR / f"{key}.json"
    cached = None
    if disk.exists():
        try:
            cached = json.loads(disk.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
        if cached and now - cached.get("fetched_at", 0) < CACHE_TTL_S:
            _memory_cache[key] = (cached["fetched_at"], cached["data"])
            return cached["data"], "open-meteo (cached)", None

    global _last_failure
    if now - _last_failure < RETRY_AFTER_S:
        return _fallback(key, cached, "weather service unreachable (retrying in a minute)")
    try:
        data = _http_get_json(build_url(lat, lon, elevation_m))
        if "daily" not in data:
            raise ValueError(data.get("reason", "unexpected response"))
    except Exception as exc:  # network down, timeout, bad response
        _last_failure = now
        code = getattr(exc, "code", None)
        detail = f"HTTP {code}" if code else type(exc).__name__
        print(f"[weather] Open-Meteo request failed: {detail} {exc}", file=sys.stderr, flush=True)
        return _fallback(key, cached, f"weather service unreachable ({detail})")

    _memory_cache[key] = (now, data)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        disk.write_text(json.dumps({"fetched_at": now, "data": data}), encoding="utf-8")
    except OSError:
        pass  # caching is best-effort
    return data, "open-meteo", None


def _recorded(key: str) -> dict | None:
    """A real forecast saved earlier for this place, if there is one."""
    path = RECORDED_DIR / f"{key}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return None if data.get("_synthetic") else data


def _fallback(key: str, cached: dict | None, error: str) -> tuple[dict | None, str, str | None]:
    """When the live service fails: last cached forecast, else a recorded real one, else nothing."""
    if cached:
        return cached["data"], "open-meteo (stale cache)", None
    recorded = _recorded(key)
    if recorded:
        return recorded, f"recorded forecast ({recorded.get('_recorded_at', 'earlier')})", None
    return None, "open-meteo", error


def _hhmm(iso: str | None) -> str | None:
    return iso[11:16] if iso and len(iso) >= 16 else None


def _computed_sun(day: Date, lat: float, lon: float) -> tuple[str | None, str | None]:
    times = sun_times(day, lat, lon)
    if times is None:
        return None, None
    return times[0].strftime("%H:%M"), times[1].strftime("%H:%M")


def parse_day(raw: dict, day: Date, lat: float, lon: float, elevation_m: float | None, source: str) -> WeatherDay:
    """Extract one day from an Open-Meteo response."""
    daily = raw.get("daily", {})
    times = daily.get("time", [])
    iso = day.isoformat()
    if iso not in times:
        sunrise, sunset = _computed_sun(day, lat, lon)
        return WeatherDay(available=False, reason="no forecast for this date", date=iso,
                          sunrise=sunrise, sunset=sunset, sun_source="computed",
                          elevation_m=elevation_m, source=source)
    i = times.index(iso)

    def val(name: str):
        values = daily.get(name) or []
        return values[i] if i < len(values) else None

    prev = [daily.get("snowfall_sum", [])[j] for j in range(max(0, i - 3), i)
            if j < len(daily.get("snowfall_sum", []))]
    prev3 = sum(v for v in prev if v is not None) if prev else None

    hourly = raw.get("hourly", {})
    h_times = hourly.get("time", [])
    day_idx = [j for j, t in enumerate(h_times) if t.startswith(iso)]
    walk_idx = [j for j in day_idx if 8 <= int(h_times[j][11:13]) <= 17]
    fl = [hourly.get("freezing_level_height", [])[j] for j in walk_idx
          if j < len(hourly.get("freezing_level_height", []))]
    fl = [v for v in fl if v is not None]
    sd = [hourly.get("snow_depth", [])[j] for j in day_idx if j < len(hourly.get("snow_depth", []))]
    sd = [v for v in sd if v is not None]

    code = val("weather_code")
    sunrise, sunset = _hhmm(val("sunrise")), _hhmm(val("sunset"))
    sun_source = "forecast"
    if not sunrise or not sunset:
        sunrise, sunset = _computed_sun(day, lat, lon)
        sun_source = "computed"

    return WeatherDay(
        available=True, date=iso,
        label=WMO_LABELS.get(int(code), f"Weather code {code}") if code is not None else None,
        weather_code=int(code) if code is not None else None,
        temp_min_c=val("temperature_2m_min"), temp_max_c=val("temperature_2m_max"),
        precip_prob_pct=val("precipitation_probability_max"), precip_mm=val("precipitation_sum"),
        wind_gust_kmh=val("wind_gusts_10m_max"), snowfall_cm=val("snowfall_sum"),
        snowfall_prev3_cm=prev3,
        snow_depth_cm=round(max(sd) * 100, 1) if sd else None,
        freezing_level_min_m=min(fl) if fl else None,
        sunrise=sunrise, sunset=sunset, sun_source=sun_source,
        elevation_m=elevation_m, source=source,
    )


def get_weather_day(lat: float, lon: float, day: Date, elevation_m: float | None = None,
                    today: Date | None = None) -> WeatherDay:
    """Weather for one place and day. Never raises; check `.available`."""
    if not demo_mode():
        today = today or rome_today()
        reason = None
        if day < today - timedelta(days=PAST_DAYS):
            reason = "date is in the past"
        elif day > today + timedelta(days=FORECAST_DAYS - 1):
            reason = f"date is more than {FORECAST_DAYS} days ahead, past the forecast range"
        if reason:
            sunrise, sunset = _computed_sun(day, lat, lon)
            return WeatherDay(available=False, reason=reason, date=day.isoformat(),
                              sunrise=sunrise, sunset=sunset, sun_source="computed",
                              elevation_m=elevation_m)

    raw, source, error = fetch_raw(lat, lon, elevation_m)
    if raw is None:
        sunrise, sunset = _computed_sun(day, lat, lon)
        return WeatherDay(available=False, reason=error, date=day.isoformat(),
                          sunrise=sunrise, sunset=sunset, sun_source="computed",
                          elevation_m=elevation_m, source=source)
    return parse_day(raw, day, lat, lon, elevation_m, source)
