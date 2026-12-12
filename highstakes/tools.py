"""Tool implementations as plain functions returning JSON-ready dicts.

The MCP server (mcp_server/server.py) and the web stub planner both call
these, so the logic lives in exactly one place. Functions never raise for
bad input: they return {"error": ..., "hint": ...} instead.
"""

from __future__ import annotations

from collections import Counter
from datetime import date as Date

from pydantic import ValidationError

from highstakes import places, scoring
from highstakes.models import EQUIPMENT, Profile, Trip
from highstakes.trips import get_trip, load_trips

MAX_RESULTS = 5


def _error(message: str, hint: str) -> dict:
    return {"error": message, "hint": hint}


def _parse_date(value: str) -> Date | None:
    try:
        return Date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _parse_profile(profile: Profile | dict | None) -> Profile:
    if profile is None:
        return Profile()
    if isinstance(profile, Profile):
        return profile
    return Profile.model_validate(profile)


def osm_link(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=14/{lat}/{lon}"


def _travel(trip: Trip, start: str, start_place, mode: str) -> int | None:
    """Minutes from `start` to the trip by `mode`, or None if unknown/not practical."""
    if places.is_rome(start):
        return getattr(trip.travel_from_rome_min, mode)
    if start_place is None or mode != "car":
        return None  # no public transport data from places other than Rome
    km = places.haversine_km(start_place.lat, start_place.lon, trip.lat, trip.lon)
    return places.estimate_car_minutes(km)


EXCLUSION_TEXT = {
    "above_experience": "above your experience level",
    "outside_area": "too far from {near}",
    "distance": "too far outside your distance range",
    "no_public_transport": "not practical by public transport",
    "travel_too_long": "longer travel than your limit",
}


def find_trips(
    activity: str,
    date: str,
    profile: Profile | dict | None = None,
    near: str | None = None,
    start: str = "Rome",
    distance_km_min: float = 0,
    distance_km_max: float = 15,
    max_travel_minutes: int | None = None,
    radius_km: float = 20,
) -> dict:
    """Search, filter and rank curated trips. See the MCP tool docstring."""
    on_date = _parse_date(date)
    if on_date is None:
        return _error(f"Invalid date {date!r}", "Use YYYY-MM-DD, e.g. 2026-12-13")
    if activity not in ("hiking", "city"):
        return _error(f"Unknown activity {activity!r}", "Use 'hiking' or 'city'")
    try:
        prof = _parse_profile(profile)
    except ValidationError as exc:
        return _error(f"Invalid profile: {exc.errors()[0]['msg']}",
                      "fitness: low|medium|high; experience: beginner|intermediate|experienced|expert_alpine")
    if distance_km_min < 0 or distance_km_max <= 0 or distance_km_min > distance_km_max:
        return _error("Invalid distance range", "Use 0 <= distance_km_min <= distance_km_max, max > 0")
    if not 1 <= radius_km <= 200:
        return _error("radius_km must be between 1 and 200", "The default is 20 km")

    start = (start or "Rome").strip()
    notes: list[str] = []
    if prof.unknown_equipment():
        notes.append(f"Ignored unknown equipment: {', '.join(prof.unknown_equipment())}. "
                     f"Known items: {', '.join(EQUIPMENT)}.")
    query = {
        "activity": activity, "date": date, "start": start, "near": near,
        "distance_km_min": distance_km_min, "distance_km_max": distance_km_max,
        "max_travel_minutes": max_travel_minutes, "radius_km": radius_km,
        "profile": prof.model_dump(),
    }

    near_place = None
    if near and near.strip():
        near_place = places.resolve_place(near)
        if near_place is None:
            notes.append(
                f"I don't know where '{near}' is yet, so I can't search around it. "
                f"Known areas: {', '.join(places.known_place_names())}."
            )
            return {"query": query, "trips": [], "excluded": {}, "notes": notes}
        query["near_resolved"] = {"name": near_place.name, "lat": near_place.lat, "lon": near_place.lon}

    start_place = None if places.is_rome(start) else places.resolve_place(start)
    if not places.is_rome(start):
        if start_place is None:
            notes.append(f"I don't know where '{start}' is, so travel times are unknown.")
        else:
            notes.append(f"Travel times from {start_place.name} are rough car estimates "
                         "(public transport times are only known from Rome).")

    excluded: Counter[str] = Counter()
    results = []
    for trip in load_trips():
        if trip.activity != activity:
            continue
        dist_from_area = None
        if near_place is not None:
            dist_from_area = places.haversine_km(near_place.lat, near_place.lon, trip.lat, trip.lon)
            if dist_from_area > radius_km:
                excluded["outside_area"] += 1
                continue
        ok, _ = scoring.grade_allowed(trip, prof.experience)
        if not ok:
            excluded["above_experience"] += 1
            continue
        if scoring.distance_outside_fraction(trip.distance_km, distance_km_min,
                                             distance_km_max) > scoring.DISTANCE_TOLERANCE:
            excluded["distance"] += 1
            continue
        minutes = _travel(trip, start, start_place, prof.transport)
        if prof.transport == "public_transport" and places.is_rome(start) and minutes is None:
            excluded["no_public_transport"] += 1
            continue
        if max_travel_minutes and minutes is not None and minutes > max_travel_minutes:
            excluded["travel_too_long"] += 1
            continue

        a = scoring.assess(trip, prof, on_date, distance_km_min, distance_km_max,
                           minutes, prof.transport, start)
        results.append({
            "trip_id": trip.id,
            "name": trip.name,
            "area": trip.area,
            "verified": trip.verified,
            "source": "curated",
            "match_score": a.match_score,
            "verdict": a.verdict,
            "reasons": a.reasons,
            "warnings": a.warnings,
            "stats": {
                "distance_km": trip.distance_km,
                "ascent_m": trip.ascent_m,
                "max_elevation_m": trip.max_elevation_m,
                "est_hours": a.est_hours,
                "difficulty": trip.difficulty,
                "travel_minutes": minutes,
                "travel_mode": prof.transport,
                "km_from_area": round(dist_from_area, 1) if dist_from_area is not None else None,
            },
            "weather_summary": None,
            "_sort": (-a.match_score, dist_from_area or 0.0),
        })

    results.sort(key=lambda r: r["_sort"])
    for r in results:
        del r["_sort"]

    if excluded:
        parts = [f"{n} {EXCLUSION_TEXT[k].format(near=near_place.name if near_place else '')}"
                 for k, n in excluded.items()]
        notes.append("Hidden trips: " + "; ".join(parts) + ".")
    if not results:
        notes.append("No trips match. Try a bigger area (radius_km), a wider distance range, "
                     "car instead of public transport, or the other activity.")
    if any(not r["verified"] for r in results):
        notes.append("Some trip data is still an unverified draft; those trips are marked verified=false.")
    notes.append("Weather and daylight are not checked yet; scores use distance, effort and travel only.")

    return {"query": query, "trips": results[:MAX_RESULTS], "excluded": dict(excluded), "notes": notes}


def get_trip_details(trip_id: str) -> dict:
    """Full record for one curated trip, plus a map link and time estimates."""
    trip = get_trip(trip_id)
    if trip is None:
        return _error(f"Unknown trip_id {trip_id!r}", "Call find_trips first and use a trip_id from its results")
    details = trip.model_dump()
    details["map_link"] = osm_link(trip.lat, trip.lon)
    details["effort_km"] = scoring.effort_km(trip)
    details["est_hours_by_fitness"] = {f: scoring.estimate_hours(trip, f) for f in scoring.FITNESS_FACTOR}
    if trip.activity == "hiking":
        details["difficulty_explained"] = scoring.GRADE_NAMES[trip.difficulty]
    return details
