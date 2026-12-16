"""Italy-wide catalogue: regions, multi-day treks, ferries, long drives, source-checked trips.

Weather comes from the synthetic fixtures (9–28 Dec 2026): 13 Dec mainly clear,
15 Dec rain, 18 Dec thunderstorms; snow lies above ~1400 m all month.
"""

from datetime import date

from highstakes import places, scoring
from highstakes.tools import assess_trip, find_trips, get_trip_details, list_trips
from highstakes.trips import get_trip, weather_points

EXPERT = {"fitness": "high", "experience": "experienced", "transport": "car"}


# --- catalogue and filters -------------------------------------------------------------

def test_list_trips_by_region_zone_and_area():
    sicily = list_trips(region="Sicilia")
    assert sicily["count"] >= 5 and all(t["region"] == "Sicily" for t in sicily["trips"])
    islands = list_trips(region="Islands")
    assert {t["region"] for t in islands["trips"]} >= {"Sicily", "Sardinia"}
    dolomites = list_trips(region="Dolomites")
    assert dolomites["count"] >= 15
    assert all("Dolomit" in t["area"] for t in dolomites["trips"])
    assert not any(t["region"] == "Basilicata" for t in dolomites["trips"])  # Lucanian "Dolomiti" don't match
    assert "Lazio" in sicily["coverage"] and len(sicily["coverage"]) == 20


def test_list_trips_treks_only_and_errors():
    treks = list_trips(activity="hiking", min_days=2)
    assert treks["count"] >= 5
    assert all(t["days"] >= 2 and "longest_day_km" in t for t in treks["trips"])
    assert "error" in list_trips(region="Atlantis")
    assert "error" in list_trips(activity="skiing")


def test_find_trips_region_filter_and_unknown_region():
    out = find_trips("hiking", "2026-12-13", EXPERT, region="Campania", start="Naples", distance_km_max=20)
    assert out["trips"] and all(t["region"] == "Campania" for t in out["trips"])
    assert out["query"]["area_filter"] == {"kind": "region", "value": "Campania"}
    assert "error" in find_trips("hiking", "2026-12-13", region="Narnia")


def test_near_an_area_name_filters_by_area():
    out = find_trips("hiking", "2026-12-13", EXPERT, near="Dolomites", start="Milan",
                     distance_km_max=25, max_days=7)
    assert out["query"]["near_resolved"]["kind"] == "area"
    assert out["trips"] and all("Dolomit" in get_trip(t["trip_id"]).area for t in out["trips"])


def test_day_trips_only_by_default():
    out = find_trips("hiking", "2026-12-13", EXPERT, region="Trentino-Alto Adige", start="Bolzano",
                     distance_km_max=40)
    assert all(t["days"] == 1 for t in out["trips"])


# --- travel: long drives and ferries ---------------------------------------------------

def test_long_drive_means_overnight_and_later_start():
    a = assess_trip("cam-vesuvio-gran-cono", "2026-12-13", EXPERT, start="Rome")
    assert a["travel_minutes"] > scoring.OVERNIGHT_DRIVE_MIN
    assert a["overnight_before"] is True
    assert scoring.START_AFTER_OVERNIGHT in str(a["daylight"])
    assert any("sleep near the start" in n for n in a["notes"])


def test_short_drive_no_overnight():
    a = assess_trip("cam-vesuvio-gran-cono", "2026-12-13", EXPERT, start="Naples")
    assert a["travel_minutes"] < 90 and a["overnight_before"] is False


def test_sardinia_needs_a_ferry():
    a = assess_trip("sar-cala-luna", "2026-12-13", EXPERT, start="Rome")
    assert a["travel_minutes"] is None
    assert "ferry" in a["travel_note"] and a["overnight_before"] is True
    local = assess_trip("sar-cala-luna", "2026-12-13", EXPERT, start="Nuoro")
    assert local["travel_minutes"] is not None and "ferry" not in local["travel_note"]


def test_sicily_by_car_includes_the_strait():
    a = assess_trip("sic-pizzo-carbonara", "2026-12-13", EXPERT, start="Reggio Calabria")
    assert a["travel_minutes"] is not None and "Strait of Messina" in a["travel_note"]
    small_island = assess_trip("sic-vulcano-gran-cratere", "2026-12-13", EXPERT, start="Palermo")
    assert small_island["travel_minutes"] is None and "Vulcano" in small_island["travel_note"]


def test_car_estimate_grows_with_distance():
    assert places.estimate_car_minutes(25) < places.estimate_car_minutes(75) < places.estimate_car_minutes(520)
    assert places.island_at(39.2, 9.1) == "Sardinia" and places.island_at(37.5, 15.1) == "Sicily"
    assert places.island_at(41.9, 12.5) is None
    assert places.island_at(38.111, 15.647) is None          # Reggio Calabria is on the mainland
    assert places.island_at(38.194, 15.554) == "Sicily"      # Messina, across the strait


# --- check status ----------------------------------------------------------------------

def test_source_checked_trip_can_reach_go_with_a_reason():
    # 24 Dec: quiet synthetic weather, and the 10 Dec snow (above 900 m) is long gone
    a = assess_trip("cam-vesuvio-gran-cono", "2026-12-24", EXPERT, start="Naples")
    assert a["check_status"] == "source_checked"
    assert a["verdict"] == "go", a["verdict_reasons"]
    assert any("checked against a published source" in r for r in a["reasons"])


def test_details_explain_the_check_and_list_sources():
    d = get_trip_details("sar-gorropu")
    assert d["check_status"] == "source_checked" and d["sources"]
    assert "check_explained" in d


# --- multi-day treks -------------------------------------------------------------------

def test_trek_has_one_weather_point_per_day():
    trek = get_trip("abr-cammino-dei-briganti")
    assert trek.multi_day and trek.days == 7
    assert len(weather_points(trek)) == 7
    assert trek.longest_day_km == max(s.distance_km for s in trek.stages)


def test_trek_is_judged_day_by_day():
    a = assess_trip("abr-cammino-dei-briganti", "2026-12-13", EXPERT, start="Rome")
    assert a["days"] == 7 and len(a["day_plans"]) == 7
    assert [d["day"] for d in a["day_plans"]] == list(range(1, 8))
    # the rain on 15 Dec (day 3) and the storms on 18 Dec (day 6) show up as prefixed reasons
    text = " ".join(a["verdict_reasons"] + a["reasons"] + a["warnings"])
    assert "Day " in text
    assert a["verdict"] in {"caution", "not_recommended"}


def test_hut_trek_out_of_hut_season_is_not_recommended():
    a = assess_trip("taa-meraner-hoehenweg", "2026-12-13", EXPERT, start="Bolzano")
    assert a["verdict"] == "not_recommended"
    assert any("hut" in r.lower() for r in a["verdict_reasons"])


def test_treks_need_a_matching_days_filter():
    short = find_trips("hiking", "2026-12-13", EXPERT, region="Abruzzo", start="Rome", distance_km_max=30)
    assert "abr-cammino-dei-briganti" not in {t["trip_id"] for t in short["trips"]}
    week = find_trips("hiking", "2026-12-13", EXPERT, region="Abruzzo", start="Rome",
                      distance_km_max=30, min_days=4, max_days=8)
    ids = {t["trip_id"] for t in week["trips"]} | set(week.get("excluded", {}))
    assert "abr-cammino-dei-briganti" in ids or any(
        "abr-cammino-dei-briganti" in str(v) for v in week.get("excluded", {}).values())


def test_pack_weight_slows_trek_days():
    trek = get_trip("abr-cammino-dei-briganti")
    day = scoring.stage_as_trip(trek, trek.stages[3])
    assert scoring.estimate_hours(day, "high", pack=True) > scoring.estimate_hours(day, "high")


def test_alpine_trips_in_december_are_not_go():
    a = assess_trip("ven-tre-cime-di-lavaredo", "2026-12-13", EXPERT, start="Venice")
    assert a["verdict"] != "go"
    assert date(2026, 12, 13).month not in get_trip("ven-tre-cime-di-lavaredo").best_months
