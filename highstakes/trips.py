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
