from datetime import date, time

import pytest

from highstakes import weather
from highstakes.sun import sun_times
from highstakes.trips import get_trip


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def test_offline_sun_times_for_rome():
    rise, sset = sun_times(date(2026, 12, 13), 41.9028, 12.4964)
    assert abs(_minutes(sset) - _minutes(time(16, 40))) <= 5
    assert abs(_minutes(rise) - _minutes(time(7, 28))) <= 5
    # summer time (CEST) is handled
    assert sun_times(date(2026, 6, 21), 41.9028, 12.4964)[1].hour == 20


def test_fixture_day_is_parsed():
    t = get_trip("terminillo-summit")
    w = weather.get_weather_day(t.lat, t.lon, date(2026, 12, 13), t.max_elevation_m)
    assert w.available
    assert w.label == "Mainly clear"
    assert w.temp_max_c < 5            # cold at 2217 m
    assert w.snow_depth_cm > 0
    assert w.snowfall_prev3_cm > 0     # snowed on 10 Dec
    assert w.sunset and w.sunrise
    assert "synthetic" in w.source


def test_demo_mode_without_fixture_is_unavailable_not_a_crash():
    w = weather.get_weather_day(45.0, 9.0, date(2026, 12, 13), 100)
    assert not w.available
    assert w.sunset  # still computed offline


def test_live_mode_beyond_forecast_range(live_mode, monkeypatch):
    monkeypatch.setattr(live_mode, "rome_today", lambda: date(2026, 12, 12))
    monkeypatch.setattr(live_mode, "_http_get_json", lambda url: pytest.fail("must not call the API"))
    w = live_mode.get_weather_day(42.0, 12.5, date(2027, 2, 1))
    assert not w.available and "forecast range" in w.reason
    assert w.sun_source == "computed" and w.sunset


def test_live_mode_network_failure_is_reported(live_mode, monkeypatch):
    monkeypatch.setattr(live_mode, "rome_today", lambda: date(2026, 12, 12))

    def boom(url):
        raise TimeoutError("no network")
    monkeypatch.setattr(live_mode, "_http_get_json", boom)
    w = live_mode.get_weather_day(42.0, 12.5, date(2026, 12, 13))
    assert not w.available and "unreachable" in w.reason


def test_live_mode_uses_stale_cache_when_service_is_down(live_mode, monkeypatch):
    import json
    monkeypatch.setattr(live_mode, "rome_today", lambda: date(2026, 12, 12))
    t = get_trip("ostia-antica")
    fixture = (live_mode.FIXTURE_DIR / f"{live_mode.location_key(t.lat, t.lon, t.max_elevation_m)}.json")
    key = live_mode.location_key(t.lat, t.lon, t.max_elevation_m)
    live_mode.CACHE_DIR.mkdir(parents=True)
    (live_mode.CACHE_DIR / f"{key}.json").write_text(
        json.dumps({"fetched_at": 0, "data": json.loads(fixture.read_text())}))

    def boom(url):
        raise OSError("down")
    monkeypatch.setattr(live_mode, "_http_get_json", boom)
    w = live_mode.get_weather_day(t.lat, t.lon, date(2026, 12, 13), t.max_elevation_m)
    assert w.available and "stale" in w.source


def test_url_has_the_parameters_we_rely_on():
    url = weather.build_url(42.47, 12.99, 2217)
    for part in ["elevation=2217", "past_days=3", "forecast_days=16", "timezone=Europe%2FRome",
                 "snow_depth", "freezing_level_height", "wind_gusts_10m_max"]:
        assert part in url
