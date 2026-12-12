"""Deterministic, explainable scoring and verdicts.

Every number comes with a reason string the UI and the agent can show.
Score (0-100): distance 25, effort 25, weather 30, travel 10, daylight 10.
The verdict is the worst result among the safety checks; the LLM may explain
it but must never upgrade it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date, datetime, timedelta

from highstakes.models import Profile, Trip, Verdict
from highstakes.weather import WeatherDay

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

WINTER_MONTHS = {11, 12, 1, 2, 3, 4}
WINTER_SNOW_ELEVATION_M = 1500
WINTER_TECH_GEAR = ("crampons", "ice_axe", "helmet")
LEAVE_AT = "08:00"
DEFAULT_TRAVEL_MIN = 60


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
    snow_on_route: bool = False
    snow_reason: str = ""
    daylight: dict = field(default_factory=dict)
    weather: WeatherDay | None = None
    missing_winter_gear: list[str] = field(default_factory=list)


# ---------- building blocks ----------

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


def snow_on_route(trip: Trip, weather: WeatherDay | None, on_date: Date) -> tuple[bool, str]:
    """Is snow or ice likely at the trip's highest point on that day?"""
    top = trip.max_elevation_m
    if weather is not None and weather.available:
        if weather.snow_depth_cm and weather.snow_depth_cm > 0:
            return True, f"About {weather.snow_depth_cm:.0f} cm of snow on the ground at {top:.0f} m"
        fresh = (weather.snowfall_cm or 0) + (weather.snowfall_prev3_cm or 0)
        if fresh > 0:
            return True, f"Fresh snow at {top:.0f} m ({fresh:.0f} cm in the last days or forecast)"
        if (weather.precip_mm or 0) > 0.5 and weather.freezing_level_min_m is not None \
                and weather.freezing_level_min_m < top:
            return True, (f"Precipitation will fall as snow above {weather.freezing_level_min_m:.0f} m "
                          f"(route reaches {top:.0f} m)")
        return False, ""
    if on_date.month in WINTER_MONTHS and top >= WINTER_SNOW_ELEVATION_M:
        return True, (f"Snow likely at {top:.0f} m in {MONTHS[on_date.month - 1]} "
                      "(seasonal assumption, no forecast available)")
    return False, ""


def daylight_plan(trip: Trip, on_date: Date, est_hours: float, travel_minutes: int | None,
                  sunset: str | None) -> dict:
    """When you'd be back vs sunset, assuming you leave the start at 08:00."""
    if not sunset:
        return {"available": False}
    leave = datetime.combine(on_date, datetime.strptime(LEAVE_AT, "%H:%M").time())
    travel = travel_minutes if travel_minutes is not None else DEFAULT_TRAVEL_MIN
    arrive = leave + timedelta(minutes=travel)
    back = arrive + timedelta(hours=est_hours)
    sunset_dt = datetime.combine(on_date, datetime.strptime(sunset, "%H:%M").time())
    margin_h = round((sunset_dt - back).total_seconds() / 3600, 1)
    latest = sunset_dt - timedelta(hours=est_hours + 1)
    return {
        "available": True,
        "leave_at": LEAVE_AT,
        "start_walking_at": arrive.strftime("%H:%M"),
        "finish_at": back.strftime("%H:%M"),
        "sunset": sunset,
        "margin_h": margin_h,
        "latest_sensible_start": latest.strftime("%H:%M"),
        "travel_assumed": travel_minutes is None,
    }


# ---------- score components ----------

def score_distance(trip: Trip, lo: float | None, hi: float | None) -> Component:
    w = WEIGHTS["distance"]
    km = f"{trip.distance_km:g} km{' of walking' if trip.activity == 'city' else ''}"
    if lo is None or hi is None:
        return Component("distance", w, w, f"{km} (no distance range given)")
    frac = distance_outside_fraction(trip.distance_km, lo, hi)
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


def score_weather(trip: Trip, weather: WeatherDay | None, snow: bool) -> Component:
    w = WEIGHTS["weather"]
    if weather is None or not weather.available:
        why = weather.reason if weather else "not checked"
        return Component("weather", w / 2, w, f"No forecast ({why})")
    summary = weather.summary()
    prob = weather.precip_prob_pct or 0
    gust = weather.wind_gust_kmh or 0
    tmax = weather.temp_max_c
    high = trip.max_elevation_m > 1000

    if trip.activity == "city":
        share = trip.outdoor_share
        penalty = 0.0
        if prob >= 60:
            penalty += 25 * share
        elif prob >= 30:
            penalty += 12 * share
        if weather.thunderstorm:
            penalty += 10 * share
        if tmax is not None and tmax >= 32 and share > 0.5:
            penalty += 10 * share
        note = f"{summary}; about {share:.0%} of this visit is outdoors"
        return Component("weather", max(0.0, w - penalty), w, note)

    penalty = 0.0
    if weather.thunderstorm:
        penalty += 20
    if prob >= 60:
        penalty += 15
    elif prob >= 30:
        penalty += 7
    if high and gust >= 80:
        penalty += 15
    elif high and gust >= 50:
        penalty += 8
    if tmax is not None and tmax >= 32:
        penalty += 10
    elif tmax is not None and tmax >= 26:
        penalty += 4
    if weather.temp_min_c is not None and weather.temp_min_c < -5:
        penalty += 5
    if snow:
        penalty += 15 if trip.exposed_or_steep else 10
    return Component("weather", max(0.0, w - penalty), w, summary)


def score_daylight(trip: Trip, plan: dict) -> Component:
    w = WEIGHTS["daylight"]
    if not plan.get("available"):
        return Component("daylight", w / 2, w, "Sunset time unknown")
    m = plan["margin_h"]
    if trip.activity == "city":
        return Component("daylight", w, w, f"Sunset {plan['sunset']}")
    if m >= 2:
        points = w
    elif m >= 1:
        points = 6
    elif m >= 0:
        points = 2
    else:
        points = 0
    hint = " (travel time assumed 1 h)" if plan["travel_assumed"] else ""
    if m >= 0:
        text = (f"Back around {plan['finish_at']} if you leave at {plan['leave_at']}{hint}; "
                f"sunset {plan['sunset']}, about {m:g} h of light to spare")
    else:
        text = (f"You'd finish around {plan['finish_at']}, after sunset ({plan['sunset']}){hint}; "
                f"start walking by {plan['latest_sensible_start']} at the latest")
    return Component("daylight", points, w, text)


def worst(a: Verdict, b: Verdict) -> Verdict:
    return a if VERDICT_ORDER[a] >= VERDICT_ORDER[b] else b


# ---------- the whole assessment ----------

def assess(
    trip: Trip,
    profile: Profile,
    on_date: Date,
    distance_km_min: float | None,
    distance_km_max: float | None,
    travel_minutes: int | None,
    travel_mode: str,
    start: str = "Rome",
    weather: WeatherDay | None = None,
) -> Assessment:
    """Score one trip for one person on one date. Pure function: weather is passed in."""
    est = estimate_hours(trip, profile.fitness)
    snow, snow_reason = snow_on_route(trip, weather, on_date)
    sunset = weather.sunset if weather else None
    plan = daylight_plan(trip, on_date, est, travel_minutes, sunset)

    components = [
        score_distance(trip, distance_km_min, distance_km_max),
        score_effort(trip, profile),
        score_weather(trip, weather, snow),
        score_travel(travel_minutes, travel_mode, start),
        score_daylight(trip, plan),
    ]
    match_score = round(sum(c.points for c in components))

    reasons = [c.reason for c in components if c.points >= 0.6 * c.max_points]
    warnings = [c.reason for c in components if c.points < 0.6 * c.max_points]
    verdict: Verdict = "go"
    verdict_reasons: list[str] = []

    def flag(level: Verdict, message: str) -> None:
        nonlocal verdict
        verdict = worst(verdict, level)
        verdict_reasons.append(message)
        if message not in warnings:
            warnings.append(message)

    hiking = trip.activity == "hiking"
    if hiking:
        reasons.append(f"Difficulty {GRADE_NAMES[trip.difficulty]}")
        reasons.append(f"About {est:g} h of walking for {profile.fitness} fitness (estimate)")

    ok, why = grade_allowed(trip, profile.experience)
    if not ok:
        flag("not_recommended", why)

    # Weather rules
    have_weather = weather is not None and weather.available
    if have_weather:
        prob = weather.precip_prob_pct or 0
        gust = weather.wind_gust_kmh or 0
        tmax = weather.temp_max_c
        high = trip.max_elevation_m > 1000
        if hiking:
            if weather.thunderstorm:
                flag("not_recommended" if trip.exposed_or_steep else "caution",
                     "Thunderstorms forecast" + (" on an exposed route" if trip.exposed_or_steep else ""))
            if high and gust >= 80:
                flag("not_recommended", f"Very strong wind: gusts of {gust:.0f} km/h at the top")
            elif high and gust >= 50:
                flag("caution", f"Strong wind: gusts of {gust:.0f} km/h at the top")
            if prob >= 60:
                flag("caution", f"Rain is likely ({prob:.0f}%): muddy, slippery trails")
            if tmax is not None and tmax >= 32:
                flag("caution", f"Very hot ({tmax:.0f} °C): start early and carry extra water")
        else:
            outdoors = trip.outdoor_share > 0.5
            if weather.thunderstorm and outdoors:
                flag("caution", "Thunderstorms forecast and most of this visit is outdoors")
            if tmax is not None and tmax >= 32 and outdoors:
                flag("caution", f"Very hot ({tmax:.0f} °C) and most of this visit is outdoors")
            if prob >= 60 and outdoors:
                warnings.append(f"Rain is likely ({prob:.0f}%) and most of this visit is outdoors")
    else:
        flag("caution", "No weather forecast available yet, so advice is based on the season only")

    # Snow and ice
    missing: list[str] = []
    if hiking and snow:
        missing = [g for g in WINTER_TECH_GEAR if not profile.owns(g)]
        if trip.exposed_or_steep and (missing or profile.experience != "expert_alpine"):
            gaps = []
            if missing:
                gaps.append("missing " + ", ".join(g.replace("_", " ") for g in missing))
            if profile.experience != "expert_alpine":
                gaps.append("needs winter mountaineering training")
            flag("not_recommended", f"{snow_reason}: steep or exposed terrain with snow/ice ({'; '.join(gaps)})")
        else:
            flag("caution", snow_reason)
    elif snow_reason:
        warnings.append(snow_reason)

    # Daylight (hikes only: walking in the dark is the risk)
    if hiking and plan.get("available"):
        if plan["margin_h"] < 0:
            flag("not_recommended",
                 f"You'd finish after sunset ({plan['sunset']}); start walking by "
                 f"{plan['latest_sensible_start']} or pick a shorter route")
        elif plan["margin_h"] < 1:
            flag("caution", f"Less than 1 h of daylight to spare (sunset {plan['sunset']})")

    if on_date.month not in trip.best_months:
        flag("caution", f"{MONTHS[on_date.month - 1]} is outside the usual season for this trip")

    if not trip.verified:
        flag("caution", "Route data not yet verified, so double-check distance and difficulty before you go")

    return Assessment(
        match_score=max(0, min(100, match_score)),
        verdict=verdict,
        components=components,
        reasons=reasons,
        warnings=warnings,
        verdict_reasons=verdict_reasons,
        est_hours=est,
        snow_on_route=snow,
        snow_reason=snow_reason,
        daylight=plan,
        weather=weather,
        missing_winter_gear=missing if (hiking and snow and trip.exposed_or_steep) else [],
    )
