"""OpenStreetMap fallback, with the network mocked."""

import pytest

from highstakes import osm
from highstakes.tools import find_trips

NOMINATIM_FLORENCE = [{"lat": "43.7696", "lon": "11.2558", "name": "Firenze",
                       "display_name": "Firenze, Toscana, Italia"}]
# Prato is not in data/places.json, so finding it needs OpenStreetMap (Florence now is).
NOMINATIM_PRATO = [{"lat": "43.8777", "lon": "11.1022", "name": "Prato",
                    "display_name": "Prato, Toscana, Italia"}]
OVERPASS = {"elements": [
    {"type": "relation", "id": 111, "center": {"lat": 43.80, "lon": 11.30},
     "tags": {"route": "hiking", "name": "Sentiero di Monte Morello", "cai_scale": "E", "distance": "9,5 km"}},
    {"type": "relation", "id": 222, "center": {"lat": 43.78, "lon": 11.27},
     "tags": {"route": "hiking", "ref": "00", "operator": "CAI"}},
    {"type": "relation", "id": 333, "center": {"lat": 43.90, "lon": 11.40}, "tags": {"route": "hiking"}},
]}


@pytest.fixture
def fake_osm(monkeypatch, live_mode):
    """Live mode with OpenStreetMap answering from canned data."""
    calls = []

    def fake_get(url):
        calls.append(url)
        if "nominatim" in url:
            if "Prato" in url:
                return NOMINATIM_PRATO
            return NOMINATIM_FLORENCE if "Firenze" in url else []
        if "overpass" in url:
            return OVERPASS
        raise AssertionError(url)

    monkeypatch.setattr(osm, "_http_get_json", fake_get)
    monkeypatch.setattr(osm, "_last_failure", 0.0)
    monkeypatch.setattr(osm, "_last_nominatim", 0.0)
    osm._cache.clear()
    # weather for any curated trip would hit the network: make it fail fast instead
    monkeypatch.setattr(live_mode, "_http_get_json", lambda url: (_ for _ in ()).throw(OSError("offline")))
    yield calls
    osm._cache.clear()


@pytest.mark.parametrize("raw,km", [("7.5", 7.5), ("9,5 km", 9.5), ("12km", 12.0), ("7500 m", 7.5),
                                    ("", None), (None, None), ("long", None)])
def test_parse_distance(raw, km):
    assert osm._parse_km(raw) == km


def test_geocode_parses_nominatim(fake_osm):
    place = osm.geocode("Firenze")
    assert place.name == "Firenze" and round(place.lat, 2) == 43.77
    assert osm.geocode("Firenze") is not None and len(fake_osm) == 1  # cached


def test_routes_are_sorted_named_and_unverified(fake_osm):
    routes = osm.find_hiking_routes(43.7696, 11.2558, 20)
    assert [r["name"] for r in routes] == ["Trail 00", "Sentiero di Monte Morello"]  # nameless one skipped
    assert routes[1]["grade"] == "E" and routes[1]["distance_km"] == 9.5
    assert all(r["verified"] is False and r["map_link"].startswith("https://www.openstreetmap.org/relation/")
               for r in routes)


def test_find_trips_far_from_curated_area_lists_osm_leads(fake_osm):
    out = find_trips("hiking", "2026-12-13", None, near="Prato")
    assert out["query"]["near_resolved"]["source"] == "openstreetmap"
    assert out["trips"] == []                      # nothing curated near Prato
    assert len(out["osm_routes"]) == 2
    assert any("treat them as leads" in n for n in out["notes"])


def test_network_failure_is_safe(monkeypatch, live_mode):
    def boom(url):
        raise TimeoutError
    monkeypatch.setattr(osm, "_http_get_json", boom)
    monkeypatch.setattr(osm, "_last_failure", 0.0)
    osm._cache.clear()
    assert osm.geocode("Somewhere") is None
    assert osm.find_hiking_routes(43.0, 11.0) == []


def test_demo_mode_never_calls_the_network(monkeypatch):
    monkeypatch.setattr(osm, "_http_get_json", lambda url: pytest.fail("network call in demo mode"))
    osm._cache.clear()
    assert osm.geocode("Prato") is None
    out = find_trips("hiking", "2026-12-13", None, near="Prato")
    assert "demo mode" in out["notes"][0]


def test_web_planner_summarises_osm_leads(fake_osm):
    from highstakes.contract import PlanRequest
    from web.stub_planner import plan
    resp = plan(PlanRequest(activity="hiking", near="Prato", date="2026-12-13", today="2026-12-12"))
    assert resp.options == []
    assert resp.summary.startswith("No checked trips near Prato")
    assert any("openstreetmap.org/relation/111" in n for n in resp.notes)
