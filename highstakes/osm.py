"""OpenStreetMap fallback: find places (Nominatim) and hiking routes (Overpass).

Used only when the curated data can't answer:
- `geocode` locates a place that isn't in data/places.json (e.g. "Florence"),
- `find_hiking_routes` lists route=hiking relations near a place.

Routes found here are LEADS, not recommendations: OpenStreetMap often lacks
distance, climb and elevation, so High Stakes doesn't give them a verdict or a
gear list. It shows them clearly labelled as unverified, with a map link.

Everything fails safe: no internet, demo mode or a slow server just means
"nothing found", never an error or a guess.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request

from highstakes.models import Place
from highstakes.places import haversine_km
from highstakes.weather import demo_mode

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "HighStakes/0.1 (hackathon trip planner; contact via github.com/MadForPolandPPre/high_stakes)"
TIMEOUT_S = 10
CACHE_TTL_S = 24 * 3600
RETRY_AFTER_S = 60
MAX_ROUTES = 5

_cache: dict[str, tuple[float, object]] = {}
_last_failure = 0.0
_last_nominatim = 0.0
_lock = threading.Lock()


def _http_get_json(url: str) -> object:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _cached_get(url: str, polite_delay_s: float = 0.0) -> object | None:
    """GET JSON with a memory cache and a pause after failures. None on any problem."""
    global _last_failure, _last_nominatim
    now = time.time()
    if url in _cache and now - _cache[url][0] < CACHE_TTL_S:
        return _cache[url][1]
    if demo_mode() or now - _last_failure < RETRY_AFTER_S:
        return None
    try:
        if polite_delay_s:  # Nominatim's usage policy: at most 1 request per second
            with _lock:
                wait = polite_delay_s - (time.time() - _last_nominatim)
                if wait > 0:
                    time.sleep(wait)
                _last_nominatim = time.time()
        data = _http_get_json(url)
    except Exception:
        _last_failure = time.time()
        return None
    _cache[url] = (now, data)
    return data


def geocode(name: str) -> Place | None:
    """Locate a place in Italy by name, or None."""
    if not name or not name.strip():
        return None
    url = NOMINATIM_URL + "?" + urllib.parse.urlencode(
        {"q": name.strip(), "format": "jsonv2", "limit": 1, "countrycodes": "it"})
    data = _cached_get(url, polite_delay_s=1.0)
    if not isinstance(data, list) or not data:
        return None
    hit = data[0]
    try:
        label = hit.get("name") or hit.get("display_name", name).split(",")[0]
        return Place(name=label, aliases=[], lat=float(hit["lat"]), lon=float(hit["lon"]))
    except (KeyError, TypeError, ValueError):
        return None


def _parse_km(value: str | None) -> float | None:
    """'7.5', '7,5 km', '12km', '7500 m' -> km."""
    if not value:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|m)?\b", value.lower())
    if not m:
        return None
    number = float(m.group(1).replace(",", "."))
    if m.group(2) == "m" or (m.group(2) is None and number > 200):
        number /= 1000
    return round(number, 1) if 0 < number < 300 else None


def overpass_query(lat: float, lon: float, radius_km: float) -> str:
    return (f"[out:json][timeout:20];"
            f'relation["route"="hiking"](around:{int(radius_km * 1000)},{lat:.5f},{lon:.5f});'
            f"out center tags 40;")


def find_hiking_routes(lat: float, lon: float, radius_km: float = 20) -> list[dict]:
    """Hiking routes mapped on OpenStreetMap near a point, closest first. Unverified leads."""
    url = OVERPASS_URL + "?" + urllib.parse.urlencode({"data": overpass_query(lat, lon, radius_km)})
    data = _cached_get(url)
    if not isinstance(data, dict):
        return []
    routes = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        center = el.get("center") or {}
        name = tags.get("name") or (f"Trail {tags['ref']}" if tags.get("ref") else None)
        if not name or "lat" not in center:
            continue
        routes.append({
            "name": name,
            "ref": tags.get("ref"),
            "grade": tags.get("cai_scale") or tags.get("sac_scale"),
            "distance_km": _parse_km(tags.get("distance")),
            "operator": tags.get("operator"),
            "km_from_area": round(haversine_km(lat, lon, center["lat"], center["lon"]), 1),
            "map_link": f"https://www.openstreetmap.org/relation/{el.get('id')}",
            "verified": False,
        })
    routes.sort(key=lambda r: r["km_from_area"])
    return routes[:MAX_ROUTES]


def describe_route(r: dict) -> str:
    """One line for notes and the UI."""
    bits = []
    if r.get("grade"):
        bits.append(f"grade {r['grade']}")
    if r.get("distance_km"):
        bits.append(f"{r['distance_km']:g} km")
    bits.append(f"{r['km_from_area']:g} km away")
    return f"{r['name']} ({', '.join(bits)}): {r['map_link']}"
