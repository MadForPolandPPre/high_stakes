"""Find where a place is, and measure distances.

Looks names up in data/places.json first (Italian cities and hiking areas);
tools.py falls back to Nominatim (OpenStreetMap) for anything else.
Also knows Italy's regions and zones, and which places are islands (ferry needed).
"""

from __future__ import annotations

import json
import math
import unicodedata
from functools import lru_cache

from highstakes.models import Place
from highstakes.trips import DATA_DIR

ROME_NAMES = {"rome", "roma"}


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.lower().replace("'", " ").replace("-", " ").split())


@lru_cache(maxsize=1)
def load_places() -> tuple[Place, ...]:
    raw = json.loads((DATA_DIR / "places.json").read_text(encoding="utf-8"))
    return tuple(Place.model_validate(item) for item in raw)


def resolve_place(name: str) -> Place | None:
    """Return the known place matching `name` (case and accent insensitive)."""
    wanted = _normalise(name)
    if not wanted:
        return None
    for place in load_places():
        if wanted in {_normalise(n) for n in [place.name, *place.aliases]}:
            return place
    return None


def known_place_names() -> list[str]:
    return [p.name for p in load_places()]


def is_rome(name: str) -> bool:
    return _normalise(name) in ROME_NAMES


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance between two points on Earth, in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def estimate_car_minutes(km_straight_line: float) -> int:
    """Rough car time. Roads are ~1.3x the straight line. Short trips average ~55 km/h;
    longer ones are mostly motorway (~85 km/h after the first stretch)."""
    road_km = km_straight_line * 1.3
    if road_km <= 50:
        return round(road_km / 55 * 60)
    return round(15 + road_km / 85 * 60)


# ---------- islands (a ferry is needed to cross) ----------

# Rough bounding boxes (lat_min, lat_max, lon_min, lon_max). Small islands are named per trip.
_ISLAND_BOXES = {
    "Sardinia": (38.8, 41.35, 8.1, 9.9),
    "Sicily": (36.6, 38.35, 12.35, 15.68),
}
SICILY_FERRY_MIN = 45  # Strait of Messina crossing, with waiting time


def island_at(lat: float, lon: float) -> str | None:
    for name, (a, b, c, d) in _ISLAND_BOXES.items():
        if a <= lat <= b and c <= lon <= d:
            # The Sicily box also covers the tip of Calabria (Reggio, Villa San Giovanni):
            # east of 15.60 only the Capo Peloro corner, north of 38.24, is Sicily.
            if name == "Sicily" and lon > 15.60 and lat < 38.24:
                continue
            return name
    return None


# ---------- regions and zones ----------

REGIONS: dict[str, list[str]] = {
    "Aosta Valley": ["valle d aosta", "valle daosta", "vallee d aoste", "aosta valley", "vda"],
    "Piedmont": ["piemonte"],
    "Lombardy": ["lombardia"],
    "Trentino-Alto Adige": ["trentino alto adige", "trentino", "alto adige", "south tyrol", "sudtirol",
                            "suedtirol", "trentino south tyrol"],
    "Veneto": [],
    "Friuli-Venezia Giulia": ["friuli venezia giulia", "friuli", "fvg"],
    "Liguria": [],
    "Emilia-Romagna": ["emilia romagna", "emilia", "romagna"],
    "Tuscany": ["toscana"],
    "Umbria": [],
    "Marche": ["the marches", "le marche"],
    "Lazio": ["latium"],
    "Abruzzo": ["abruzzi"],
    "Molise": [],
    "Campania": [],
    "Apulia": ["puglia"],
    "Basilicata": ["lucania"],
    "Calabria": [],
    "Sicily": ["sicilia"],
    "Sardinia": ["sardegna"],
}
ZONES: dict[str, list[str]] = {
    "Alps": ["alpi", "the alps", "alpine", "dolomites and alps"],
    "North": ["northern italy", "north italy", "nord", "northern apennines"],
    "Centre": ["central italy", "centro", "center", "centre italy", "central apennines"],
    "South": ["southern italy", "south italy", "sud", "mezzogiorno"],
    "Islands": ["isole", "the islands", "italian islands"],
}


def _lookup(table: dict[str, list[str]], name: str) -> str | None:
    wanted = _normalise(name)
    for canonical, aliases in table.items():
        if wanted in {_normalise(canonical), *(_normalise(a) for a in aliases)}:
            return canonical
    return None


def resolve_region(name: str) -> str | None:
    """'Sicilia' -> 'Sicily'. None if it isn't an Italian region name."""
    return _lookup(REGIONS, name) if name else None


def resolve_zone(name: str) -> str | None:
    """'south italy' -> 'South'. None if it isn't a zone name."""
    return _lookup(ZONES, name) if name else None


def normalise(text: str) -> str:
    return _normalise(text)
