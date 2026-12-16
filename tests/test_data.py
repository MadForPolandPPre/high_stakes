from highstakes.places import REGIONS, ZONES, island_at, load_places, resolve_place
from highstakes.trips import load_trips, weather_points
from highstakes.weather import FIXTURE_DIR, location_key

DEMO_TRIPS = {"tivoli-monte-catillo", "lucretili-monte-gennaro", "terminillo-summit",
              "rieti-monte-navegna", "soratte-sant-oreste", "tivoli-villas", "orvieto",
              "civita-di-bagnoregio", "ostia-antica", "castelli-romani-towns"}


def test_trips_load_and_ids_are_unique():
    trips = load_trips()
    assert len(trips) >= 20
    assert len({t.id for t in trips}) == len(trips)


def test_demo_trips_present():
    assert DEMO_TRIPS <= {t.id for t in load_trips()}


def test_grades_match_activity():
    for t in load_trips():
        if t.activity == "hiking":
            assert t.difficulty in {"T", "E", "EE", "EEA"}, t.id
        else:
            assert t.difficulty in {"easy", "moderate"}, t.id
            assert t.visit_hours, t.id


def test_coordinates_are_in_italy():
    for t in load_trips():
        for lat, lon, _ in weather_points(t):
            assert 35.4 < lat < 47.2 and 6.5 < lon < 18.6, t.id


def test_numbers_are_sane():
    for t in load_trips():
        assert all(1 <= m <= 12 for m in t.best_months), t.id
        if t.multi_day:
            assert len(t.stages) == t.days, t.id
            assert 0 < t.longest_day_km < 40, t.id
            assert 0 <= t.hardest_day_ascent_m < 2000, t.id
            assert abs(sum(s.distance_km for s in t.stages) - t.distance_km) < 0.15 * t.distance_km, t.id
            assert max(s.max_elevation_m for s in t.stages) == t.max_elevation_m, t.id
        else:
            assert 0 < t.distance_km < 40, t.id
            assert 0 <= t.ascent_m < 2000, t.id


def test_regions_zones_and_islands():
    for t in load_trips():
        assert t.region in REGIONS, t.id
        assert t.zone in ZONES, t.id
        big_island = island_at(t.lat, t.lon)
        if big_island:
            assert t.island == big_island and t.region == big_island, t.id
        if t.zone == "Islands":
            assert t.island, t.id


def test_italy_catalogue_is_source_checked():
    trips = load_trips()
    checked = [t for t in trips if t.check_status == "source_checked"]
    assert len(checked) >= 100
    for t in checked:
        assert t.activity == "hiking", t.id
        assert t.difficulty in {"T", "E", "EE"}, t.id  # no via ferrata (EEA) in the Italy-wide set
        assert t.sources and all(s.startswith("https://") for s in t.sources), t.id
        assert t.verify_notes, t.id
    for zone in ZONES:
        assert any(t.zone == zone for t in checked), zone


def test_places_resolve_with_aliases_and_accents():
    assert resolve_place("roma").name == "Rome"
    assert resolve_place("  TIVOLI ").name == "Tivoli"
    assert resolve_place("Pian de' Valli").name == "Terminillo"
    assert resolve_place("Atlantis") is None
    assert resolve_place("milano").name == "Milan"
    assert resolve_place("Cortina").name == "Cortina d'Ampezzo"
    assert len(load_places()) >= 90


def test_every_trip_has_a_weather_fixture():
    missing = [t.id for t in load_trips() for lat, lon, elev in weather_points(t)
               if not (FIXTURE_DIR / f"{location_key(lat, lon, elev)}.json").exists()]
    assert not missing, (f"No weather fixture for {missing}. After editing coordinates or elevation in "
                         "trips.json, run: python scripts/make_synthetic_fixtures.py")
