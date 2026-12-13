from highstakes.places import load_places, resolve_place
from highstakes.trips import load_trips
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


def test_coordinates_are_in_central_italy():
    for t in load_trips():
        assert 41.0 < t.lat < 43.2 and 11.4 < t.lon < 14.1, t.id


def test_numbers_are_sane():
    for t in load_trips():
        assert 0 < t.distance_km < 40, t.id
        assert 0 <= t.ascent_m < 2000, t.id
        assert all(1 <= m <= 12 for m in t.best_months), t.id


def test_places_resolve_with_aliases_and_accents():
    assert resolve_place("roma").name == "Rome"
    assert resolve_place("  TIVOLI ").name == "Tivoli"
    assert resolve_place("Pian de' Valli").name == "Terminillo"
    assert resolve_place("Atlantis") is None
    assert len(load_places()) >= 20


def test_every_trip_has_a_weather_fixture():
    missing = [t.id for t in load_trips()
               if not (FIXTURE_DIR / f"{location_key(t.lat, t.lon, t.max_elevation_m)}.json").exists()]
    assert not missing, (f"No weather fixture for {missing}. After editing coordinates or elevation in "
                         "trips.json, run: python scripts/make_synthetic_fixtures.py")
