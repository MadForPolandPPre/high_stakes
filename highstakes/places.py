"""Find where a place is, and measure distances.

Phase 1: looks names up in data/places.json only.
Phase 4 adds Nominatim (OpenStreetMap) for places not in that file.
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
    """Rough car time: roads are ~1.3x the straight line, at ~60 km/h average."""
    return round(km_straight_line * 1.3 / 60 * 60)
