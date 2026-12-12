"""Deterministic, explainable scoring.

Every number comes with a reason string the UI and the agent can show.
Phase 1 scores distance, effort and travel time, plus a season check.
Phase 2 adds the weather (30 points) and daylight (10 points) components
and the weather-based verdict rules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date

from highstakes.models import Profile, Trip, Verdict

FITNESS_FACTOR = {"low": 1.3, "medium": 1.0, "high": 0.85}

# Comfortable "effort km" (distance + ascent/100) per fitness level.
COMFORT_EFFORT_KM = {"low": 10, "medium": 18, "high": 28}

ALLOWED_GRADES = {
    "beginner": {"T", "E"},
    "intermediate": {"T", "E"},
    "experienced": {"T", "E", "EE"},
    "expert_alpine": {"T", "E", "EE", "EEA"},
}
BEGINNER_E_MAX_ASCENT_M = 600

# find_trips drops trips more than 25% outside the requested distance range.
DISTANCE_TOLERANCE = 0.25

WEIGHTS = {"distance": 25, "effort": 25, "weather": 30, "travel": 10, "daylight": 10}

VERDICT_ORDER: dict[Verdict, int] = {"go": 0, "caution": 1, "not_recommended": 2}

GRADE_NAMES = {
    "T": "T (tourist path: easy, clear paths)",
    "E": "E (hiking trail: marked, some uneven or steep sections)",
    "EE": "EE (for experienced hikers: steep, rough or exposed sections)",
    "EEA": "EEA (via ferrata: equipment and training required)",
}

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


@dataclass
class Component:
    name: str
    points: float
    max_points: float
    reason: str

    def as_dict(self) -> dict:
        return {"name": self.name, "points": round(self.points, 1),
                "max_points": self.max_points, "reason": self.reason}


@dataclass
class Assessment:
    match_score: int
    verdict: Verdict
    components: list[Component]
    reasons: list[str]          # why it fits
    warnings: list[str]         # what to watch out for
    verdict_reasons: list[str]  # why the verdict is what it is
    est_hours: float
    pending: list[str] = field(default_factory=list)  # checks not done yet


def estimate_hours(trip: Trip, fitness: str) -> float:
    """Hiking: (km / 4 + ascent / 500) x fitness factor. City: visit_hours."""
    if trip.activity == "city" and trip.visit_hours:
        return float(trip.visit_hours)
    hours = (trip.distance_km / 4 + trip.ascent_m / 500) * FITNESS_FACTOR[fitness]
    return round(hours, 1)


def effort_km(trip: Trip) -> float:
    """Distance plus climbing, as flat-km equivalent (100 m up = 1 km)."""
    return round(trip.distance_km + trip.ascent_m / 100, 1)


def grade_allowed(trip: Trip, experience: str) -> tuple[bool, str]:
    """Is this trip's difficulty within the person's experience?"""
    if trip.activity != "hiking":
        return True, ""
    if trip.difficulty not in ALLOWED_GRADES[experience]:
        return False, f"Grade {GRADE_NAMES[trip.difficulty]} is above {experience.replace('_', ' ')} level"
    if experience == "beginner" and trip.difficulty == "E" and trip.ascent_m > BEGINNER_E_MAX_ASCENT_M:
        return False, (f"{trip.ascent_m:.0f} m of climbing on an E trail is a lot for a beginner "
                       f"(limit {BEGINNER_E_MAX_ASCENT_M} m)")
    return True, ""


def distance_outside_fraction(distance: float, lo: float, hi: float) -> float:
    """0 inside the range; otherwise how far outside, as a fraction of the nearest edge."""
    if distance > hi:
        return (distance - hi) / hi if hi > 0 else float("inf")
    if distance < lo:
        return (lo - distance) / lo if lo > 0 else 0.0
    return 0.0


def score_distance(trip: Trip, lo: float, hi: float) -> Component:
    w = WEIGHTS["distance"]
    frac = distance_outside_fraction(trip.distance_km, lo, hi)
    label = "walking" if trip.activity == "city" else ""
    km = f"{trip.distance_km:g} km{' of ' + label if label else ''}"
    if frac == 0:
        return Component("distance", w, w, f"{km}, inside your {lo:g}–{hi:g} km range")
    points = w * max(0.0, 1 - frac / 0.2)  # 10% outside = half points, 20% = none
    side = "longer" if trip.distance_km > hi else "shorter"
    return Component("distance", points, w, f"{km}, a bit {side} than your {lo:g}–{hi:g} km range")


def score_effort(trip: Trip, profile: Profile) -> Component:
    w = WEIGHTS["effort"]
    comfort = COMFORT_EFFORT_KM[profile.fitness]
    effort = effort_km(trip)
    what = (f"{trip.distance_km:g} km + {trip.ascent_m:.0f} m of climbing "
            f"(about {effort:g} flat-km of effort)")
    if effort <= comfort:
        points = float(w)
        reason = f"{what}: comfortable for {profile.fitness} fitness"
    else:
        points = w * max(0.0, 1 - (effort - comfort) / (0.5 * comfort))
        reason = f"{what}: harder than comfortable for {profile.fitness} fitness"
    if trip.activity == "hiking" and profile.experience == "beginner" and trip.difficulty == "E":
        points = max(0.0, points - 5)
        reason += "; grade E is at the top of beginner level"
    return Component("effort", points, w, reason)


def score_travel(minutes: int | None, mode: str, start: str) -> Component:
    w = WEIGHTS["travel"]
    how = "by car" if mode == "car" else "by public transport"
    if minutes is None:
        return Component("travel", w / 2, w, f"Travel time {how} from {start} unknown")
    if minutes <= 45:
        points = w
    elif minutes <= 90:
        points = 7
    elif minutes <= 120:
        points = 4
    else:
        points = 1
    return Component("travel", points, w, f"About {minutes} min {how} from {start}")


def worst(a: Verdict, b: Verdict) -> Verdict:
    return a if VERDICT_ORDER[a] >= VERDICT_ORDER[b] else b


def assess(
    trip: Trip,
    profile: Profile,
    on_date: Date,
    distance_km_min: float,
    distance_km_max: float,
    travel_minutes: int | None,
    travel_mode: str,
    start: str = "Rome",
) -> Assessment:
    """Score one trip for one person on one date. Pure function, no network."""
    components = [
        score_distance(trip, distance_km_min, distance_km_max),
        score_effort(trip, profile),
        score_travel(travel_minutes, travel_mode, start),
    ]
    pending = ["weather", "daylight"]  # added in phase 2
    available_max = sum(c.max_points for c in components)
    match_score = round(100 * sum(c.points for c in components) / available_max)

    reasons = [c.reason for c in components if c.points >= 0.6 * c.max_points]
    warnings = [c.reason for c in components if c.points < 0.6 * c.max_points]
    verdict: Verdict = "go"
    verdict_reasons: list[str] = []

    ok, why = grade_allowed(trip, profile.experience)
    if trip.activity == "hiking":
        reasons.append(f"Difficulty {GRADE_NAMES[trip.difficulty]}")
    if not ok:
        verdict = worst(verdict, "not_recommended")
        verdict_reasons.append(why)
        warnings.append(why)

    if on_date.month not in trip.best_months:
        verdict = worst(verdict, "caution")
        msg = f"{MONTHS[on_date.month - 1]} is outside the usual season for this trip"
        verdict_reasons.append(msg)
        warnings.append(msg)

    if not trip.verified:
        verdict = worst(verdict, "caution")
        msg = "Route data not yet verified, so double-check distance and difficulty before you go"
        verdict_reasons.append(msg)
        warnings.append(msg)

    est = estimate_hours(trip, profile.fitness)
    if trip.activity == "hiking":
        reasons.append(f"About {est:g} h of walking for {profile.fitness} fitness (estimate)")

    return Assessment(
        match_score=match_score,
        verdict=verdict,
        components=components,
        reasons=reasons,
        warnings=warnings,
        verdict_reasons=verdict_reasons,
        est_hours=est,
        pending=pending,
    )
