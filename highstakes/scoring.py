"""Deterministic, explainable scoring and verdicts.

Every number comes with a reason string the UI and the agent can show.
Score (0-100): distance 25, effort 25, weather 30, travel 10, daylight 10.
The verdict is the worst result among the safety checks; the LLM may explain
it but must never upgrade it.

Multi-day treks are judged day by day (each stage with that day's weather at its
own highest point), then combined: the trek's verdict is its worst day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date, datetime, timedelta

from highstakes.models import Profile, Stage, Trip, Verdict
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
# Drives longer than this are assumed to happen the day before (you sleep near the start).
OVERNIGHT_DRIVE_MIN = 180
START_AFTER_OVERNIGHT = "08:30"
PACK_FACTOR = 1.1  # carrying a multi-day pack is slower and harder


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
    day_plans: list[dict] = field(default_factory=list)  # treks only: one entry per day
    overnight_before: bool = False


# ---------- building blocks ----------

def estimate_hours(trip: Trip | Stage, fitness: str, pack: bool = False) -> float:
    """Hiking: (km / 4 + ascent / 500) x fitness factor (x1.1 with a multi-day pack).
    City: visit_hours."""
    if getattr(trip, "activity", "hiking") == "city" and getattr(trip, "visit_hours", None):
        return float(trip.visit_hours)
    hours = (trip.distance_km / 4 + trip.ascent_m / 500) * FITNESS_FACTOR[fitness]
    return round(hours * (PACK_FACTOR if pack else 1.0), 1)


def effort_km(trip: Trip) -> float:
    """Distance plus climbing, as flat-km equivalent (100 m up = 1 km)."""
    return round(trip.distance_km + trip.ascent_m / 100, 1)


def grade_allowed(trip: Trip, experience: str) -> tuple[bool, str]:
    """Is this trip's difficulty within the person's experience?"""
    if trip.activity != "hiking":
        return True, ""
    if trip.difficulty not in ALLOWED_GRADES[experience]:
        return False, f"Grade {GRADE_NAMES[trip.difficulty]} is above {experience.replace('_', ' ')} level"
    ascent = trip.hardest_day_ascent_m
    if experience == "beginner" and trip.difficulty == "E" and ascent > BEGINNER_E_MAX_ASCENT_M:
        per_day = " in a day" if trip.multi_day else ""
        return False, (f"{ascent:.0f} m of climbing{per_day} on an E trail is a lot for a beginner "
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
                  sunset: str | None, overnight_before: bool = False) -> dict:
    """When you'd be back vs sunset, assuming you leave the start at 08:00
    (or start walking at 08:30 after sleeping nearby, when the drive is long)."""
    if not sunset:
        return {"available": False}
    leave = datetime.combine(on_date, datetime.strptime(LEAVE_AT, "%H:%M").time())
    if overnight_before:
        arrive = datetime.combine(on_date, datetime.strptime(START_AFTER_OVERNIGHT, "%H:%M").time())
        travel = None
    else:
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
        "travel_assumed": travel_minutes is None and not overnight_before,
        "overnight_before": overnight_before,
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


def score_effort(trip: Trip, profile: Profile, pack: bool = False) -> Component:
    w = WEIGHTS["effort"]
    comfort = COMFORT_EFFORT_KM[profile.fitness]
    effort = round(effort_km(trip) * (PACK_FACTOR if pack else 1.0), 1)
    with_pack = " with a multi-day pack" if pack else ""
    what = (f"{trip.distance_km:g} km + {trip.ascent_m:.0f} m of climbing{with_pack} "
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


def score_travel(minutes: int | None, mode: str, start: str, note: str = "") -> Component:
    w = WEIGHTS["travel"]
    how = "by car" if mode == "car" else "by public transport"
    extra = f" ({note})" if note else ""
    if minutes is None:
        return Component("travel", w / 2, w, f"Travel time {how} from {start} unknown{extra}")
    if minutes <= 45:
        points = w
    elif minutes <= 90:
        points = 7
    elif minutes <= 120:
        points = 4
    else:
        points = 1
    hours = f" (about {minutes / 60:.0f} h)" if minutes >= 120 else ""
    return Component("travel", points, w, f"About {minutes} min{hours} {how} from {start}{extra}")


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
    start = (f"start walking at {plan['start_walking_at']} after sleeping nearby"
             if plan.get("overnight_before") else f"leave at {plan['leave_at']}{hint}")
    if m >= 0:
        text = (f"Back around {plan['finish_at']} if you {start}; "
                f"sunset {plan['sunset']}, about {m:g} h of light to spare")
    else:
        text = (f"You'd finish around {plan['finish_at']}, after sunset ({plan['sunset']}), if you {start}; "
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
    weather: WeatherDay | list[WeatherDay | None] | None = None,
    travel_note: str = "",
    overnight_before: bool | None = None,
    _stage: bool = False,
) -> Assessment:
    """Score one trip for one person on one date. Pure function: weather is passed in.

    For a multi-day trek, `weather` is a list with one entry per day (or None).
    `overnight_before`: True when the person sleeps near the start (long drive or ferry);
    by default, any drive over 3 h.
    """
    if overnight_before is None:
        overnight_before = travel_minutes is not None and travel_minutes > OVERNIGHT_DRIVE_MIN
    if trip.multi_day:
        weathers = weather if isinstance(weather, list) else [weather] * trip.days
        return assess_trek(trip, profile, on_date, distance_km_min, distance_km_max, travel_minutes,
                           travel_mode, start, weathers, travel_note, overnight_before)
    if isinstance(weather, list):
        weather = weather[0] if weather else None

    est = estimate_hours(trip, profile.fitness, pack=_stage)
    snow, snow_reason = snow_on_route(trip, weather, on_date)
    sunset = weather.sunset if weather else None
    plan = daylight_plan(trip, on_date, est, travel_minutes, sunset, overnight_before)

    components = [
        score_distance(trip, distance_km_min, distance_km_max),
        score_effort(trip, profile, pack=_stage),
        score_weather(trip, weather, snow),
        score_travel(travel_minutes, travel_mode, start, travel_note),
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
    if hiking and not _stage:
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
    elif not _stage:  # treks report missing forecast days together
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

    if not _stage:
        if on_date.month not in trip.best_months:
            flag("caution", f"{MONTHS[on_date.month - 1]} is outside the usual season for this trip")
        _data_status(trip, flag, reasons)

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
        overnight_before=overnight_before,
    )


def _data_status(trip: Trip, flag, reasons: list[str]) -> None:
    if trip.check_status == "draft":
        flag("caution", "Trip data not yet verified, so double-check distance and difficulty before you go")
    elif trip.check_status == "source_checked":
        reasons.append("Route data checked against a published source (see links); not walked by our team")


# ---------- multi-day treks ----------

def stage_as_trip(trip: Trip, stage: Stage) -> Trip:
    """One day of a trek, shaped like a day hike so the day-hike rules apply to it."""
    return trip.model_copy(update={
        "name": f"{trip.name}, day {stage.day}",
        "distance_km": stage.distance_km, "ascent_m": stage.ascent_m,
        "max_elevation_m": stage.max_elevation_m,
        "lat": stage.lat if stage.lat is not None else trip.lat,
        "lon": stage.lon if stage.lon is not None else trip.lon,
        "days": 1, "stages": [],
    })


def _day_ranges(days: list[int]) -> str:
    """[1, 2, 3, 6] -> '1–3, 6'."""
    out, run = [], []
    for d in days:
        if run and d != run[-1] + 1:
            out.append(run)
            run = []
        run.append(d)
    if run:
        out.append(run)
    return ", ".join(f"{r[0]}–{r[-1]}" if len(r) > 1 else f"{r[0]}" for r in out)


def _combined_weather(weathers: list[WeatherDay | None]) -> WeatherDay | None:
    """Worst values over the trek's forecast days (for the gear list and the summary)."""
    have = [w for w in weathers if w is not None and w.available]
    first = next((w for w in weathers if w is not None), None)
    if not have:
        return first
    def pick(attr, fn):
        vals = [getattr(w, attr) for w in have if getattr(w, attr) is not None]
        return fn(vals) if vals else None
    wettest = max(have, key=lambda w: (w.thunderstorm, w.precip_prob_pct or 0))
    return have[0].model_copy(update={
        "label": f"Worst of {len(have)} forecast days: {wettest.label}" if len(have) > 1 else wettest.label,
        "weather_code": wettest.weather_code,
        "temp_min_c": pick("temp_min_c", min), "temp_max_c": pick("temp_max_c", max),
        "precip_prob_pct": pick("precip_prob_pct", max), "wind_gust_kmh": pick("wind_gust_kmh", max),
        "elevation_m": pick("elevation_m", max),
        "sunrise": first.sunrise if first else None, "sunset": first.sunset if first else None,
    })


def assess_trek(trip: Trip, profile: Profile, on_date: Date, lo: float | None, hi: float | None,
                travel_minutes: int | None, travel_mode: str, start: str,
                weathers: list[WeatherDay | None], travel_note: str, overnight_before: bool) -> Assessment:
    days: list[tuple[Stage, Date, Assessment]] = []
    for stage in trip.stages:
        d = on_date + timedelta(days=stage.day - 1)
        w = weathers[stage.day - 1] if stage.day - 1 < len(weathers) else None
        first = stage.day == 1
        a = assess(stage_as_trip(trip, stage), profile, d, lo, hi,
                   travel_minutes if first else 0, travel_mode, start, weather=w,
                   travel_note=travel_note if first else "",
                   overnight_before=overnight_before if first else False, _stage=True)
        days.append((stage, d, a))

    n = len(days)

    def merge(lists: list[list[str]]) -> list[str]:
        """Messages every day shares are listed once; others are prefixed with their day."""
        counts: dict[str, int] = {}
        for msgs in lists:
            for m in dict.fromkeys(msgs):
                counts[m] = counts.get(m, 0) + 1
        out: list[str] = []
        for (stage, _, _), msgs in zip(days, lists):
            for m in msgs:
                line = m if counts[m] == n else f"Day {stage.day}: {m}"
                if line not in out:
                    out.append(line)
        return out

    # Components: travel from day 1; every other component from its worst day.
    components = []
    for i, name in enumerate(WEIGHTS):
        if name == "travel":
            components.append(days[0][2].components[i])
            continue
        stage, _, a = min(days, key=lambda x: x[2].components[i].points)
        c = a.components[i]
        components.append(Component(c.name, c.points, c.max_points, f"Hardest day ({stage.day}): {c.reason}"))
    match_score = round(sum(c.points for c in components))

    verdict: Verdict = "go"
    for _, _, a in days:
        verdict = worst(verdict, a.verdict)
    verdict_reasons = merge([a.verdict_reasons for _, _, a in days])
    warnings = merge([[w for w in a.warnings if w not in a.verdict_reasons] for _, _, a in days])

    total_h = sum(a.est_hours for _, _, a in days)
    longest = max(days, key=lambda x: x[2].est_hours)
    reasons = [
        f"{trip.days}-day trek: {trip.distance_km:g} km and {trip.ascent_m:.0f} m of climbing in total",
        f"Longest day: {longest[0].distance_km:g} km, about {longest[2].est_hours:g} h with a pack "
        f"(about {total_h:g} h of walking over {trip.days} days)",
        f"Difficulty {GRADE_NAMES[trip.difficulty]}" if trip.activity == "hiking" else "",
    ]
    reasons = [r for r in reasons if r] + [c.reason for c in components if c.points >= 0.6 * c.max_points]

    def flag(level: Verdict, message: str) -> None:
        nonlocal verdict
        verdict = worst(verdict, level)
        verdict_reasons.append(message)
        if message not in warnings:
            warnings.append(message)

    no_forecast = [s.day for s, _, a in days if a.weather is None or not a.weather.available]
    if no_forecast:
        which = "all days" if len(no_forecast) == n else f"day{'s' if len(no_forecast) > 1 else ''} " \
            + _day_ranges(no_forecast)
        flag("caution", f"No weather forecast yet for {which}, so advice for those days is based on the season only")

    months = sorted({d.month for _, d, _ in days})
    off = [m for m in months if m not in trip.best_months]
    if off:
        names = " and ".join(MONTHS[m - 1] for m in off)
        if trip.relies_on_huts:
            flag("not_recommended", f"The huts on this trek are usually closed in {names}; outside the season "
                                    "you'd need winter bivouac and navigation skills")
        else:
            flag("caution", f"{names} is outside the usual season for this trek")
    if trip.relies_on_huts:
        warnings.append("Book the huts (rifugi) in advance: in summer they fill up weeks ahead")
    _data_status(trip, flag, reasons)

    day_plans = []
    for stage, d, a in days:
        w = a.weather
        day_plans.append({
            "day": stage.day, "date": d.isoformat(), "name": stage.name,
            "distance_km": stage.distance_km, "ascent_m": stage.ascent_m,
            "max_elevation_m": stage.max_elevation_m, "est_hours": a.est_hours,
            "overnight": stage.overnight, "verdict": a.verdict,
            "weather": w.summary() if w is not None else "not checked",
            "finish_at": a.daylight.get("finish_at"), "sunset": a.daylight.get("sunset"),
            "snow_on_route": a.snow_on_route,
        })

    tightest = min(days, key=lambda x: x[2].daylight.get("margin_h", 99) if x[2].daylight.get("available") else 99)
    daylight = {**tightest[2].daylight, "day": tightest[0].day}
    snowy = next((a for _, _, a in days if a.snow_on_route), None)
    missing = sorted({g for _, _, a in days for g in a.missing_winter_gear})
    return Assessment(
        match_score=max(0, min(100, match_score)),
        verdict=verdict,
        components=components,
        reasons=reasons,
        warnings=warnings,
        verdict_reasons=list(dict.fromkeys(verdict_reasons)),
        est_hours=longest[2].est_hours,
        snow_on_route=snowy is not None,
        snow_reason=snowy.snow_reason if snowy else "",
        daylight=daylight,
        weather=_combined_weather([a.weather for _, _, a in days]),
        missing_winter_gear=missing,
        day_plans=day_plans,
        overnight_before=overnight_before,
    )
