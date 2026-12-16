"""Load the curated trips from data/trips.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from highstakes.models import Trip

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@lru_cache(maxsize=1)
def load_trips() -> tuple[Trip, ...]:
    raw = json.loads((DATA_DIR / "trips.json").read_text(encoding="utf-8"))
    trips = tuple(Trip.model_validate(item) for item in raw)
    ids = [t.id for t in trips]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate trip ids in trips.json: {sorted(duplicates)}")
    return trips


def get_trip(trip_id: str) -> Trip | None:
    return next((t for t in load_trips() if t.id == trip_id), None)


def weather_points(trip: Trip) -> list[tuple[float, float, float]]:
    """Where to get the weather for a trip: (lat, lon, elevation) of its highest point,
    one per day for multi-day treks (each stage's end point at that stage's highest point)."""
    if not trip.multi_day:
        return [(trip.lat, trip.lon, trip.max_elevation_m)]
    return [(s.lat if s.lat is not None else trip.lat,
             s.lon if s.lon is not None else trip.lon,
             s.max_elevation_m) for s in trip.stages]
