from datetime import date

import pytest

from highstakes import gear, scoring
from highstakes.models import Profile
from highstakes.tools import get_gear_list
from highstakes.trips import get_trip
from highstakes.weather import WeatherDay


def _names(section):
    return [i["item"] for i in section]


def test_city_trip_on_rainy_day_gets_umbrella_and_cash():
    g = get_gear_list("orvieto", "2026-12-15")
    assert "Umbrella" in _names(g["essential"])
    assert "Some cash" in _names(g["essential"])
    assert not g["technical"]


def test_snowy_steep_mountain_needs_technical_gear():
    g = get_gear_list("terminillo-summit", "2026-12-13",
                      {"experience": "expert_alpine", "equipment": ["crampons"]})
    assert {"Crampons", "Ice axe", "Helmet"} <= set(_names(g["technical"]))
    assert g["missing_required"] == ["Ice axe", "Helmet"]
    assert "Check the Meteomont avalanche bulletin" in _names(g["essential"])
    assert "Hat and gloves" in _names(g["essential"])


def test_easy_low_hike_has_no_technical_gear():
    g = get_gear_list("castelli-lago-albano-rim", "2026-12-13")
    assert not g["technical"] and not g["missing_required"]
    assert "Hiking shoes or boots" in _names(g["essential"])


def test_owned_flag_uses_profile():
    g = get_gear_list("terminillo-summit", "2026-12-13", {"equipment": ["hiking_boots"]})
    boots = next(i for i in g["essential"] if i["item"] == "Hiking shoes or boots")
    assert boots["owned"] is True


def test_items_are_not_duplicated_across_rules():
    g = get_gear_list("terminillo-summit", "2026-12-13")
    all_items = _names(g["essential"]) + _names(g["recommended"]) + _names(g["technical"])
    assert len(all_items) == len(set(all_items))


def test_hot_day_rules():
    trip = get_trip("ostia-antica")
    hot = WeatherDay(available=True, date="2026-07-20", temp_min_c=22, temp_max_c=34,
                     precip_prob_pct=0, wind_gust_kmh=10, sunrise="05:50", sunset="20:40")
    a = scoring.assess(trip, Profile(), date(2026, 7, 20), 0, 6, 40, "car", weather=hot)
    g = gear.gear_list(trip, date(2026, 7, 20), Profile(), a)
    assert {"Sun hat", "Sunscreen"} <= set(_names(g["essential"]))
    assert a.verdict == "caution"  # 34 °C and mostly outdoors


def test_unknown_condition_in_rules_is_an_error():
    with pytest.raises(ValueError):
        gear.rule_matches({"moon_phase": "full"}, {})
