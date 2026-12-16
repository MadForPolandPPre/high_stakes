"""Tool implementations as plain functions returning JSON-ready dicts.

The MCP server (mcp_server/server.py) and the web stub planner both call
these, so the logic lives in exactly one place. Functions never raise for
bad input: they return {"error": ..., "hint": ...} instead.
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date as Date, timedelta

from pydantic import ValidationError

from highstakes import osm, places, scoring
from highstakes.gear import gear_list
from highstakes.models import EQUIPMENT, Place, Profile, Trip
from highstakes.trips import get_trip, load_trips, weather_points
from highstakes.weather import ATTRIBUTION, WeatherDay, demo_mode, get_weather_day

MAX_RESULTS = 5
WEATHER_CANDIDATES = 8  # fetch weather only for the best few, to keep it fast

EXCLUSION_TEXT = {
    "above_experience": "above your experience level",
    "outside_area": "too far from {near}",
    "distance": "too far outside your distance range",
    "no_public_transport": "not practical by public transport",
    "travel_too_long": "longer travel than your limit",
    "outside_region": "outside {near}",
    "days": "a different number of days",
}
MAX_DAYS = 30


# ---------- input helpers ----------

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


def _profile_or_error(profile) -> tuple[Profile | None, dict | None]:
    try:
        return _parse_profile(profile), None
    except ValidationError as exc:
        return None, _error(f"Invalid profile: {exc.errors()[0]['msg']}",
                            "fitness: low|medium|high; experience: beginner|intermediate|"
                            "experienced|expert_alpine; transport: car|public_transport")


def osm_link(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=14/{lat}/{lon}"


def resolve_place_any(name: str) -> tuple[Place | None, str]:
    """Local place index first, then OpenStreetMap. Returns (place, source)."""
    place = places.resolve_place(name)
    if place is not None:
        return place, "local"
    place = osm.geocode(name)
    return (place, "openstreetmap") if place else (None, "")


def _resolve_start(start: str) -> tuple[str, Place | None, list[str]]:
    start = (start or "Rome").strip()
    if places.is_rome(start):
        return start, places.resolve_place("Rome"), []
    place, _ = resolve_place_any(start)
    if place is None:
        return start, None, [f"I don't know where '{start}' is, so travel times are unknown."]
    return start, place, [f"Travel times from {place.name} are rough car estimates "
                          "(public transport times are only known from Rome, for trips in Lazio)."]


def _trip_island(trip: Trip) -> str | None:
    return trip.island or places.island_at(trip.lat, trip.lon)


def _travel(trip: Trip, start: str, start_place: Place | None, mode: str) -> tuple[int | None, str, bool]:
    """(minutes, note, overnight_before) from `start` to the trip by `mode`.

    minutes is None if unknown or not practical. overnight_before means the person
    should sleep near the start the night before (long drive or a ferry)."""
    curated = trip.travel_from_rome_min if places.is_rome(start) else None
    if curated is not None:
        minutes = getattr(curated, mode)
        return minutes, "", minutes is not None and minutes > scoring.OVERNIGHT_DRIVE_MIN
    if start_place is None:
        return None, "", False

    island = _trip_island(trip)
    start_island = places.island_at(start_place.lat, start_place.lon)
    km = places.haversine_km(start_place.lat, start_place.lon, trip.lat, trip.lon)
    ferry = island is not None and island != start_island
    if ferry and island != "Sicily":
        return None, f"needs a ferry to {island}", True
    if mode != "car":
        return None, ("public transport times are only known from Rome"
                      if not ferry else "needs the ferry to Sicily"), km > 150
    minutes = places.estimate_car_minutes(km)
    note = "rough estimate"
    if ferry:  # mainland <-> Sicily: the Strait of Messina
        minutes += places.SICILY_FERRY_MIN
        note = "rough estimate, including the ferry across the Strait of Messina"
    return minutes, note, minutes > scoring.OVERNIGHT_DRIVE_MIN


def weather_for_trip(trip: Trip, on_date: Date) -> WeatherDay | list[WeatherDay]:
    """Weather at the trip's highest point (worst case for hikes).
    Treks: a list, one day each, at that day's end point and highest point."""
    points = weather_points(trip)
    if not trip.multi_day:
        lat, lon, elev = points[0]
        return get_weather_day(lat, lon, on_date, elev)
    return [get_weather_day(lat, lon, on_date + timedelta(days=i), elev)
            for i, (lat, lon, elev) in enumerate(points)]


def _flat(weathers: list) -> list[WeatherDay]:
    out = []
    for w in weathers:
        out.extend(w if isinstance(w, list) else [w])
    return out


def _area_filter(near: str) -> tuple[str, str] | None:
    """('region', 'Sicily'), ('zone', 'Alps') or ('area', 'dolomites') if `near` names one."""
    region = places.resolve_region(near)
    if region:
        return "region", region
    zone = places.resolve_zone(near)
    if zone:
        return "zone", zone
    wanted = places.normalise(near)
    if len(wanted) >= 4 and places.resolve_place(near) is None:
        for trip in load_trips():
            if f" {wanted} " in f" {places.normalise(trip.area)} ":
                return "area", wanted
    return None


def _in_area(trip: Trip, area: tuple[str, str]) -> bool:
    kind, value = area
    if kind == "region":
        return trip.region == value
    if kind == "zone":
        return trip.zone == value
    return f" {value} " in f" {places.normalise(trip.area)} "


def _trip_summary(trip: Trip) -> dict:
    """Compact catalogue entry (list_trips and the AI agent's trip list)."""
    entry = {
        "trip_id": trip.id, "name": trip.name, "activity": trip.activity, "region": trip.region,
        "zone": trip.zone, "area": trip.area, "days": trip.days, "distance_km": trip.distance_km,
        "ascent_m": trip.ascent_m, "max_elevation_m": trip.max_elevation_m,
        "difficulty": trip.difficulty, "best_months": trip.best_months,
        "highlights": trip.highlights, "check_status": trip.check_status,
    }
    if trip.multi_day:
        entry["longest_day_km"] = trip.longest_day_km
    return entry


def _weather_brief(w: WeatherDay | None) -> dict | None:
    if w is None:
        return None
    return {
        "available": w.available, "summary": w.summary(), "label": w.label,
        "temp_min_c": w.temp_min_c, "temp_max_c": w.temp_max_c,
        "precip_prob_pct": w.precip_prob_pct, "wind_gust_kmh": w.wind_gust_kmh,
        "sunrise": w.sunrise, "sunset": w.sunset, "elevation_m": w.elevation_m,
        "source": w.source, "reason": w.reason,
    }


def _weather_notes(weathers: list[WeatherDay]) -> list[str]:
    notes = []
    sources = {w.source for w in weathers if w.available}
    if any(s and "synthetic" in s for s in sources):
        notes.append("Weather is SYNTHETIC demo data, not a real forecast "
                     "(record real data with scripts/record_fixtures.py).")
    missing = sorted({w.reason for w in weathers if not w.available and w.reason})
    if missing:
        notes.append("No weather forecast for some trips: " + "; ".join(missing)
                     + ". Verdicts are at least 'caution' and sunset times are computed offline.")
    recorded = sorted({s for s in sources if s and s.startswith("recorded forecast")})
    if recorded and not demo_mode():
        notes.append("The live weather service didn't answer, so this uses a real forecast saved earlier: "
                     + ", ".join(recorded) + ".")
    if any(s and "stale" in s for s in sources):
        notes.append("The weather service didn't answer; using an older cached forecast.")
    if sources:
        notes.append(ATTRIBUTION)
    return notes


# ---------- core ranking (shared by find_trips and assess_trip) ----------

def _rank(activity: str, on_date: Date, prof: Profile, near_place: Place | None, start: str,
          start_place: Place | None, lo: float, hi: float, max_travel: int | None,
          radius_km: float, exclude_id: str | None = None, area: tuple[str, str] | None = None,
          min_days: int = 1, max_days: int = 1,
          ) -> tuple[list[dict], Counter, list[WeatherDay], list[str]]:
    excluded: Counter[str] = Counter()
    hidden_above_experience: list[str] = []
    candidates = []
    for trip in load_trips():
        if trip.activity != activity or trip.id == exclude_id:
            continue
        if not min_days <= trip.days <= max_days:
            excluded["days"] += 1
            continue
        if area is not None and not _in_area(trip, area):
            excluded["outside_region"] += 1
            continue
        dist_from_area = None
        if near_place is not None:
            dist_from_area = places.haversine_km(near_place.lat, near_place.lon, trip.lat, trip.lon)
            if dist_from_area > radius_km:
                excluded["outside_area"] += 1
                continue
        if not scoring.grade_allowed(trip, prof.experience)[0]:
            excluded["above_experience"] += 1
            hidden_above_experience.append(trip.id)
            continue
        # Treks: the distance range is per day (the longest day must fit).
        if scoring.distance_outside_fraction(trip.longest_day_km, lo, hi) > scoring.DISTANCE_TOLERANCE:
            excluded["distance"] += 1
            continue
        minutes, note, overnight = _travel(trip, start, start_place, prof.transport)
        if (prof.transport == "public_transport" and places.is_rome(start) and minutes is None
                and trip.travel_from_rome_min is not None):
            excluded["no_public_transport"] += 1
            continue
        if max_travel and (minutes is None and note.startswith("needs a ferry")
                           or minutes is not None and minutes > max_travel):
            excluded["travel_too_long"] += 1
            continue
        pre = scoring.assess(trip, prof, on_date, lo, hi, minutes, prof.transport, start,
                             travel_note=note, overnight_before=overnight)
        candidates.append((pre.match_score, dist_from_area or 0.0, trip, (minutes, note, overnight)))

    candidates.sort(key=lambda c: (-c[0], c[1]))
    shortlist = candidates[:WEATHER_CANDIDATES]
    with ThreadPoolExecutor(max_workers=WEATHER_CANDIDATES) as pool:
        weathers = list(pool.map(lambda c: weather_for_trip(c[2], on_date), shortlist))

    results = []
    for (_, dist, trip, (minutes, note, overnight)), w in zip(shortlist, weathers):
        a = scoring.assess(trip, prof, on_date, lo, hi, minutes, prof.transport, start, weather=w,
                           travel_note=note, overnight_before=overnight)
        results.append({
            "trip_id": trip.id,
            "name": trip.name,
            "area": trip.area,
            "region": trip.region,
            "days": trip.days,
            "highlights": trip.highlights,
            "verified": trip.verified,
            "check_status": trip.check_status,
            "source": "curated",
            "match_score": a.match_score,
            "verdict": a.verdict,
            "verdict_reasons": a.verdict_reasons,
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
                "travel_note": note,
                "km_from_area": round(dist, 1) if near_place is not None else None,
                "days": trip.days,
            },
            "weather_summary": _weather_brief(a.weather),
            "snow_on_route": a.snow_on_route,
            "daylight": a.daylight,
            "overnight_before": a.overnight_before,
            "day_plans": a.day_plans,
            "_sort": (-a.match_score, scoring.VERDICT_ORDER[a.verdict], dist),
        })
    results.sort(key=lambda r: r["_sort"])
    for r in results:
        del r["_sort"]
    return results, excluded, _flat(weathers), hidden_above_experience


# ---------- the tools ----------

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
    region: str | None = None,
    min_days: int = 1,
    max_days: int = 1,
) -> dict:
    """Search, filter and rank curated trips. See the MCP tool docstring."""
    on_date = _parse_date(date)
    if on_date is None:
        return _error(f"Invalid date {date!r}", "Use YYYY-MM-DD, e.g. 2026-12-13")
    if activity not in ("hiking", "city"):
        return _error(f"Unknown activity {activity!r}", "Use 'hiking' or 'city'")
    prof, err = _profile_or_error(profile)
    if err:
        return err
    if distance_km_min < 0 or distance_km_max <= 0 or distance_km_min > distance_km_max:
        return _error("Invalid distance range", "Use 0 <= distance_km_min <= distance_km_max, max > 0")
    if not 1 <= radius_km <= 200:
        return _error("radius_km must be between 1 and 200", "The default is 20 km")
    if not 1 <= min_days <= max_days <= MAX_DAYS:
        return _error("Invalid days range", f"Use 1 <= min_days <= max_days <= {MAX_DAYS}; 1/1 = day trips")
    area = None
    if region and region.strip():
        area = _area_filter(region)
        if area is None or area[0] == "area":
            return _error(f"Unknown region {region!r}",
                          "Use an Italian region (e.g. Sicily, Tuscany, Trentino-Alto Adige) or a zone: "
                          + ", ".join(places.ZONES))

    notes: list[str] = []
    if prof.unknown_equipment():
        notes.append(f"Ignored unknown equipment: {', '.join(prof.unknown_equipment())}. "
                     f"Known items: {', '.join(EQUIPMENT)}.")
    start, start_place, start_notes = _resolve_start(start)
    notes += start_notes
    query = {
        "activity": activity, "date": date, "start": start, "near": near,
        "distance_km_min": distance_km_min, "distance_km_max": distance_km_max,
        "max_travel_minutes": max_travel_minutes, "radius_km": radius_km,
        "region": region, "min_days": min_days, "max_days": max_days,
        "profile": prof.model_dump(),
    }

    near_place = None
    if area is None and near and near.strip():
        area = _area_filter(near)
        if area is not None:
            query["near_resolved"] = {"name": near.strip(), "kind": area[0]}
            near = None
    if area is not None:
        label = area[1] if area[0] != "area" else query.get("near_resolved", {}).get("name", area[1])
        query["area_filter"] = {"kind": area[0], "value": label}
    if near and near.strip():
        near_place, source = resolve_place_any(near)
        if near_place is None:
            offline = " (place search needs internet, and demo mode is on)" if demo_mode() else ""
            notes.append(
                f"I couldn't find where '{near}' is{offline}, so I can't search around it. "
                "Try a town or city, an Italian region (e.g. Sicily, Tuscany) or a zone: "
                + ", ".join(places.ZONES) + "."
            )
            return {"query": query, "trips": [], "excluded": {}, "hidden_above_experience": [],
                    "osm_routes": [], "notes": notes}
        query["near_resolved"] = {"name": near_place.name, "lat": near_place.lat, "lon": near_place.lon,
                                  "source": source}
        if source == "openstreetmap":
            notes.append(f"Located '{near}' with OpenStreetMap ({near_place.lat:.3f}, {near_place.lon:.3f}).")

    results, excluded, weathers, hidden = _rank(activity, on_date, prof, near_place, start, start_place,
                                                distance_km_min, distance_km_max, max_travel_minutes, radius_km,
                                                area=area, min_days=min_days, max_days=max_days)

    # Few checked trips here: list OpenStreetMap routes as unverified leads (no verdicts on unchecked data).
    osm_routes: list[dict] = []
    if activity == "hiking" and near_place is not None and len(results) < 2:
        osm_routes = osm.find_hiking_routes(near_place.lat, near_place.lon, radius_km)
        if osm_routes:
            notes.append(
                f"OpenStreetMap lists {len(osm_routes)} hiking routes near {near_place.name}. They aren't "
                "checked, so they get no verdict or gear list: treat them as leads. "
                + " | ".join(osm.describe_route(r) for r in osm_routes))

    if excluded:
        where = near_place.name if near_place else (query.get("area_filter") or {}).get("value", "")
        parts = [f"{n} {EXCLUSION_TEXT[k].format(near=where)}" for k, n in excluded.items()
                 if k != "days"]
        notes.append("Hidden trips: " + "; ".join(parts) + ".")
    if parts_days := excluded.get("days"):
        kind = "day trips" if max_days == 1 else f"trips of {min_days}–{max_days} days"
        notes.append(f"Showing {kind} only ({parts_days} trips of other lengths hidden; "
                     "use min_days/max_days for multi-day treks).")
    if not results:
        notes.append("No trips match. Try a bigger area (radius_km), a wider distance range, "
                     "car instead of public transport, or the other activity.")
    if any(r["check_status"] == "draft" for r in results):
        notes.append("Some trip data is still an unverified draft (check_status=draft): never better than caution.")
    if any(r.get("overnight_before") for r in results):
        notes.append("For trips far from your start, the plan assumes you sleep nearby the night before "
                     f"and start walking at {scoring.START_AFTER_OVERNIGHT}.")
    notes += _weather_notes(weathers)

    return {"query": query, "trips": results[:MAX_RESULTS], "excluded": dict(excluded),
            "hidden_above_experience": hidden, "osm_routes": osm_routes, "notes": notes}


def get_trip_details(trip_id: str) -> dict:
    """Full record for one curated trip, plus a map link and time estimates."""
    trip = get_trip(trip_id)
    if trip is None:
        return _error(f"Unknown trip_id {trip_id!r}", "Call find_trips first and use a trip_id from its results")
    details = trip.model_dump()
    details["map_link"] = osm_link(trip.lat, trip.lon)
    details["effort_km"] = scoring.effort_km(trip)
    if trip.multi_day:
        details["est_hours_by_fitness"] = {
            f: [scoring.estimate_hours(s, f, pack=True) for s in trip.stages] for f in scoring.FITNESS_FACTOR}
        details["est_hours_note"] = "Per day, with a multi-day pack"
        details["stage_map_links"] = [osm_link(s.lat, s.lon) for s in trip.stages
                                      if s.lat is not None and s.lon is not None]
    else:
        details["est_hours_by_fitness"] = {f: scoring.estimate_hours(trip, f) for f in scoring.FITNESS_FACTOR}
    if trip.activity == "hiking":
        details["difficulty_explained"] = scoring.GRADE_NAMES[trip.difficulty]
    details["check_explained"] = {
        "verified": "Checked on the ground by the High Stakes team.",
        "source_checked": "Distance, climb and grade checked against the published pages in `sources`.",
        "draft": "Draft data, not checked yet: double-check before you go.",
    }[trip.check_status]
    return details


def list_trips(region: str | None = None, activity: str | None = None,
               min_days: int = 1, max_days: int = MAX_DAYS) -> dict:
    """The curated catalogue, compact. No weather or verdicts: use find_trips/assess_trip for those."""
    area = None
    if region and region.strip():
        area = _area_filter(region)
        if area is None:
            return _error(f"Unknown region or area {region!r}",
                          "Use an Italian region (e.g. Sicily), a zone (" + ", ".join(places.ZONES)
                          + ") or an area name such as Dolomites")
    if activity not in (None, "hiking", "city"):
        return _error(f"Unknown activity {activity!r}", "Use 'hiking' or 'city', or omit it")
    trips = [t for t in load_trips()
             if (activity is None or t.activity == activity) and min_days <= t.days <= max_days
             and (area is None or _in_area(t, area))]
    regions = Counter(t.region for t in load_trips())
    return {"count": len(trips), "trips": [_trip_summary(t) for t in trips],
            "coverage": dict(sorted(regions.items())), "zones": list(places.ZONES)}


def get_weather(lat: float, lon: float, date: str, elevation_m: float | None = None) -> dict:
    """Daily weather summary for any place. Never guesses: check `available`."""
    on_date = _parse_date(date)
    if on_date is None:
        return _error(f"Invalid date {date!r}", "Use YYYY-MM-DD, e.g. 2026-12-13")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return _error("Invalid coordinates", "lat in [-90, 90], lon in [-180, 180]")
    w = get_weather_day(lat, lon, on_date, elevation_m)
    return {**w.model_dump(), "summary": w.summary(), "thunderstorm": w.thunderstorm}


def _assess_trip(trip_id: str, date: str, profile, start: str,
                 distance_km_min: float | None, distance_km_max: float | None):
    """Shared by assess_trip and get_gear_list. Returns (context, error)."""
    trip = get_trip(trip_id)
    if trip is None:
        return None, _error(f"Unknown trip_id {trip_id!r}", "Call find_trips first and use a trip_id from its results")
    on_date = _parse_date(date)
    if on_date is None:
        return None, _error(f"Invalid date {date!r}", "Use YYYY-MM-DD, e.g. 2026-12-13")
    prof, err = _profile_or_error(profile)
    if err:
        return None, err
    start, start_place, notes = _resolve_start(start)
    minutes, travel_note, overnight = _travel(trip, start, start_place, prof.transport)
    w = weather_for_trip(trip, on_date)
    a = scoring.assess(trip, prof, on_date, distance_km_min, distance_km_max,
                       minutes, prof.transport, start, weather=w,
                       travel_note=travel_note, overnight_before=overnight)
    if overnight:
        notes = notes + [f"This plan assumes you sleep near the start the night before and start walking at "
                         f"{scoring.START_AFTER_OVERNIGHT}."]
    return {"trip": trip, "date": on_date, "profile": prof, "start": start,
            "start_place": start_place, "minutes": minutes, "travel_note": travel_note,
            "assessment": a, "notes": notes + _weather_notes(_flat([w]))}, None


def assess_trip(trip_id: str, date: str, profile: Profile | dict | None = None, start: str = "Rome",
                distance_km_min: float | None = None, distance_km_max: float | None = None) -> dict:
    """Verdict, score breakdown, daylight plan and weather for one trip."""
    ctx, err = _assess_trip(trip_id, date, profile, start, distance_km_min, distance_km_max)
    if err:
        return err
    trip, a, prof = ctx["trip"], ctx["assessment"], ctx["profile"]

    alternatives = []
    if a.verdict == "not_recommended":
        near = Place(name=trip.area, lat=trip.lat, lon=trip.lon)
        alts, _, _, _ = _rank(trip.activity, ctx["date"], prof, near, ctx["start"], ctx["start_place"],
                              0, max(8.0, trip.longest_day_km * 1.3), None, 60, exclude_id=trip.id,
                              max_days=trip.days)
        alternatives = [
            {"trip_id": r["trip_id"], "name": r["name"], "verdict": r["verdict"],
             "match_score": r["match_score"], "km_from_this_trip": r["stats"]["km_from_area"]}
            for r in alts if r["verdict"] != "not_recommended"
        ][:2]

    return {
        "trip_id": trip.id,
        "name": trip.name,
        "verified": trip.verified,
        "check_status": trip.check_status,
        "days": trip.days,
        "date": date,
        "verdict": a.verdict,
        "verdict_reasons": a.verdict_reasons,
        "match_score": a.match_score,
        "score_breakdown": [c.as_dict() for c in a.components],
        "reasons": a.reasons,
        "warnings": a.warnings,
        "est_hours": a.est_hours,
        "daylight": a.daylight,
        "snow_on_route": a.snow_on_route,
        "snow_reason": a.snow_reason,
        "missing_winter_gear": a.missing_winter_gear,
        "travel_minutes": ctx["minutes"],
        "travel_mode": prof.transport,
        "travel_note": ctx["travel_note"],
        "overnight_before": a.overnight_before,
        "day_plans": a.day_plans,
        "weather": _weather_brief(a.weather),
        "safer_alternatives": alternatives,
        "notes": ctx["notes"],
    }


def get_gear_list(trip_id: str, date: str, profile: Profile | dict | None = None,
                  start: str = "Rome") -> dict:
    """Gear for one trip on one date for one person."""
    ctx, err = _assess_trip(trip_id, date, profile, start, None, None)
    if err:
        return err
    trip, a = ctx["trip"], ctx["assessment"]
    gear = gear_list(trip, ctx["date"], ctx["profile"], a)
    return {
        "trip_id": trip.id,
        "name": trip.name,
        "date": date,
        **gear,
        "conditions": {
            "weather": a.weather.summary() if a.weather else None,
            "snow_on_route": a.snow_on_route,
            "snow_reason": a.snow_reason,
            "est_hours": a.est_hours,
            "sunset": a.daylight.get("sunset"),
        },
        "notes": ctx["notes"],
    }
