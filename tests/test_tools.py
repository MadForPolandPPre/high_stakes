from highstakes.tools import find_trips, get_trip_details

BEGINNER = {"fitness": "medium", "experience": "beginner", "equipment": ["hiking_boots", "rain_jacket"]}


def test_hike_near_tivoli_for_beginner():
    out = find_trips("hiking", "2026-12-13", BEGINNER, near="Tivoli", distance_km_min=0, distance_km_max=10)
    assert "error" not in out
    trips = out["trips"]
    assert trips and trips[0]["trip_id"] == "tivoli-monte-catillo"
    for t in trips:
        assert t["stats"]["difficulty"] in {"T", "E"}
        assert t["stats"]["distance_km"] <= 10 * 1.25
        assert t["reasons"]
    assert out["excluded"].get("above_experience", 0) >= 1


def test_results_sorted_and_capped():
    out = find_trips("city", "2026-12-13", None, distance_km_max=10)
    scores = [t["match_score"] for t in out["trips"]]
    assert scores == sorted(scores, reverse=True)
    assert len(scores) <= 5


def test_public_transport_hides_car_only_trips():
    out = find_trips("hiking", "2026-12-13", {"experience": "experienced", "transport": "public_transport"},
                     distance_km_max=12)
    ids = {t["trip_id"] for t in out["trips"]}
    assert "lucretili-monte-gennaro" not in ids
    assert out["excluded"].get("no_public_transport", 0) >= 1


def test_max_travel_minutes():
    out = find_trips("city", "2026-12-13", None, distance_km_max=10, max_travel_minutes=45)
    assert all(t["stats"]["travel_minutes"] <= 45 for t in out["trips"])


def test_unknown_area_is_honest_not_a_crash():
    out = find_trips("hiking", "2026-12-13", None, near="Florence")
    assert out["trips"] == []
    assert "Florence" in out["notes"][0]


def test_start_outside_rome_gives_estimates():
    out = find_trips("city", "2026-12-13", None, start="Viterbo", distance_km_max=10)
    assert any("rough car estimates" in n for n in out["notes"])


def test_unknown_equipment_is_reported_not_rejected():
    out = find_trips("hiking", "2026-12-13", {"equipment": ["Ice axe", "jetpack"]})
    assert "error" not in out
    assert out["query"]["profile"]["equipment"] == ["ice_axe", "jetpack"]
    assert any("jetpack" in n for n in out["notes"])


def test_bad_inputs_return_errors():
    assert "error" in find_trips("hiking", "13/12/2026")
    assert "error" in find_trips("skiing", "2026-12-13")
    assert "error" in find_trips("hiking", "2026-12-13", distance_km_min=10, distance_km_max=5)
    assert "error" in find_trips("hiking", "2026-12-13", {"fitness": "superhuman"})


def test_get_trip_details():
    d = get_trip_details("terminillo-summit")
    assert d["max_elevation_m"] == 2217
    assert d["map_link"].startswith("https://www.openstreetmap.org/")
    assert set(d["est_hours_by_fitness"]) == {"low", "medium", "high"}
    assert "error" in get_trip_details("does-not-exist")
