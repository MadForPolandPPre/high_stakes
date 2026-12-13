"""Golden scenarios from BUILD_PROMPT.md, run on the weather fixtures (DEMO_MODE).

Fixture calendar (synthetic): 13 Dec mainly clear, 15 Dec rain, 18 Dec thunderstorms,
snow on the ground above ~1400 m.
"""

from datetime import date

from highstakes.tools import assess_trip, find_trips
from highstakes.trips import get_trip

EXPERT_KIT = {"experience": "expert_alpine", "equipment": ["crampons", "ice_axe", "helmet", "hiking_boots"]}


def test_1_hike_near_tivoli_for_a_beginner():
    out = find_trips("hiking", "2026-12-13",
                     {"fitness": "medium", "experience": "beginner", "equipment": ["hiking_boots", "rain_jacket"]},
                     near="Tivoli", distance_km_min=0, distance_km_max=10)
    top = out["trips"][0]
    assert top["trip_id"] == "tivoli-monte-catillo"
    assert top["weather_summary"]["available"]
    assert top["daylight"]["margin_h"] > 1
    assert top["verified"] is True
    assert top["verdict"] == "go"  # checked data, clear day, plenty of daylight
    assert not any("not yet verified" in w for w in top["warnings"])


def test_2_terminillo_in_december_for_a_beginner():
    out = assess_trip("terminillo-summit", "2026-12-13", {"experience": "beginner"})
    assert out["verdict"] == "not_recommended"
    assert out["snow_on_route"]
    assert set(out["missing_winter_gear"]) == {"crampons", "ice_axe", "helmet"}
    assert any("snow" in r.lower() for r in out["verdict_reasons"])
    assert out["safer_alternatives"], "should suggest something safer"
    assert all(a["verdict"] != "not_recommended" for a in out["safer_alternatives"])


def test_3_terminillo_for_an_equipped_expert_is_caution_not_go():
    out = assess_trip("terminillo-summit", "2026-12-13", EXPERT_KIT)
    assert out["verdict"] == "caution"
    assert out["snow_on_route"] and not out["missing_winter_gear"]
    assert out["safer_alternatives"] == []


def test_3b_expert_missing_one_item_is_not_recommended():
    kit = {"experience": "expert_alpine", "equipment": ["crampons", "ice_axe"]}
    out = assess_trip("terminillo-summit", "2026-12-13", kit)
    assert out["verdict"] == "not_recommended"
    assert out["missing_winter_gear"] == ["helmet"]


def test_4_rainy_day_city_trip_prefers_indoor_sights():
    out = find_trips("city", "2026-12-15", {"transport": "public_transport"}, distance_km_max=8)
    top3 = [get_trip(t["trip_id"]) for t in out["trips"][:3]]
    assert all(t.outdoor_share <= 0.5 for t in top3)
    assert "ostia-antica" not in [t["trip_id"] for t in out["trips"][:3]]


def test_4b_same_query_on_a_dry_day_has_no_rain_penalty():
    dry = find_trips("city", "2026-12-13", {"transport": "public_transport"}, distance_km_max=8)
    wet = find_trips("city", "2026-12-15", {"transport": "public_transport"}, distance_km_max=8)
    assert dry["trips"][0]["match_score"] > wet["trips"][0]["match_score"]


def test_5_area_without_curated_trips():
    out = find_trips("hiking", "2026-12-13", None, near="Florence")
    assert out["trips"] == [] and out["notes"]


def test_6_date_past_the_forecast_range(live_mode, monkeypatch):
    monkeypatch.setattr(live_mode, "rome_today", lambda: date(2026, 12, 12))
    out = assess_trip("terminillo-summit", "2027-02-01", EXPERT_KIT)
    assert out["weather"]["available"] is False
    assert "seasonal assumption" in out["snow_reason"]
    assert any("No weather forecast" in r for r in out["verdict_reasons"])
    assert out["daylight"]["available"]  # sunset computed offline


def test_thunderstorm_on_exposed_route_is_not_recommended():
    out = assess_trip("terminillo-summit", "2026-12-18", EXPERT_KIT)
    assert out["verdict"] == "not_recommended"
    assert any("Thunderstorms" in r for r in out["verdict_reasons"])


def test_finishing_after_sunset_is_not_recommended():
    from highstakes import scoring
    from highstakes.models import Profile
    from highstakes.weather import WeatherDay
    trip = get_trip("lucretili-monte-gennaro")  # about 5 h for low fitness
    early_dark = WeatherDay(available=True, date="2026-12-13", temp_min_c=2, temp_max_c=8,
                            precip_prob_pct=0, wind_gust_kmh=10, sunrise="07:30", sunset="12:00")
    a = scoring.assess(trip, Profile(fitness="low", experience="experienced"), date(2026, 12, 13),
                       0, 12, 55, "car", weather=early_dark)
    assert a.daylight["margin_h"] < 0
    assert a.verdict == "not_recommended"
    assert any("after sunset" in r for r in a.verdict_reasons)
