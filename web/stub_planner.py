"""Rule-based planner: PlanRequest -> PlanResponse with no LLM.

Keeps the web form working without the AI agent, and is the automatic
fallback when the agent fails. Everything here comes from highstakes/tools.py,
so the facts and verdicts are the same ones the agent would get.
"""

from __future__ import annotations

from highstakes import places, tools
from highstakes.contract import (
    DISCLAIMER, DayPlan, Gear, GearItem, Option, PlanRequest, PlanResponse, RequestUnderstood, Stats, Weather,
)
from highstakes.scoring import LEAVE_AT, START_AFTER_OVERNIGHT, VERDICT_ORDER

MAX_OPTIONS = 3


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def _option(trip: dict, req: PlanRequest, profile: dict) -> Option:
    gear = tools.get_gear_list(trip["trip_id"], req.date, profile, req.start)
    details = tools.get_trip_details(trip["trip_id"])
    w = trip.get("weather_summary") or {}
    s = trip["stats"]
    # The weather line is shown on its own; don't repeat it among the reasons.
    weather_line = w.get("summary")
    why = [r for r in trip["reasons"] if r != weather_line]
    watch = [r for r in _dedupe(trip["verdict_reasons"] + trip["warnings"]) if r != weather_line]
    return Option(
        trip_id=trip["trip_id"],
        name=trip["name"],
        verified=trip["verified"],
        check_status=details.get("check_status", "draft"),
        region=details.get("region"),
        match_score=trip["match_score"],
        verdict=trip["verdict"],
        why_it_fits=why[:6],
        watch_out=watch,
        stats=Stats(distance_km=s["distance_km"], ascent_m=s["ascent_m"], est_hours=s["est_hours"],
                    difficulty=s["difficulty"], travel_minutes=s["travel_minutes"], travel_mode=s["travel_mode"],
                    travel_note=s.get("travel_note") or None, days=details.get("days", 1)),
        weather=Weather(available=bool(w.get("available")), label=w.get("label"),
                        temp_min_c=w.get("temp_min_c"), temp_max_c=w.get("temp_max_c"),
                        precip_prob_pct=w.get("precip_prob_pct"), wind_gust_kmh=w.get("wind_gust_kmh"),
                        sunrise=w.get("sunrise"), sunset=w.get("sunset")),
        gear=Gear(**{cat: [GearItem(**i) for i in gear.get(cat, [])]
                     for cat in ("essential", "recommended", "technical")}),
        missing_required=gear.get("missing_required", []),
        links=list(dict.fromkeys([details["map_link"], *details.get("links", []), *details.get("sources", [])])),
        day_plan=[DayPlan(**{k: d[k] for k in DayPlan.model_fields}) for d in trip.get("day_plans") or []],
    )


def _option_from_assessment(trip_id: str, req: PlanRequest, profile: dict) -> Option | None:
    """Build an option for a trip that find_trips hid (e.g. above the person's level),
    so the person sees *why* it isn't recommended instead of it silently disappearing."""
    a = tools.assess_trip(trip_id, req.date, profile, req.start, req.distance_km_min, req.distance_km_max)
    if "error" in a:
        return None
    details = tools.get_trip_details(trip_id)
    trip = {
        "trip_id": trip_id, "name": a["name"], "verified": a["verified"],
        "match_score": a["match_score"], "verdict": a["verdict"],
        "verdict_reasons": a["verdict_reasons"], "reasons": a["reasons"], "warnings": a["warnings"],
        "stats": {"distance_km": details["distance_km"], "ascent_m": details["ascent_m"],
                  "est_hours": a["est_hours"], "difficulty": details["difficulty"],
                  "travel_minutes": a["travel_minutes"], "travel_mode": a["travel_mode"],
                  "travel_note": a.get("travel_note")},
        "weather_summary": a["weather"],
        "day_plans": a.get("day_plans", []),
        "overnight_before": a.get("overnight_before", False),
        "alternatives": [alt["trip_id"] for alt in a["safer_alternatives"]],
    }
    return trip


def _summary(options: list[Option], hidden: list[Option], osm_routes: list[dict], area: str | None) -> str:
    if not options and osm_routes:
        return (f"No checked trips near {area}. OpenStreetMap lists {len(osm_routes)} hiking routes there, "
                "unverified: see the notes for map links.")
    if hidden:
        h = hidden[0]
        reason = h.watch_out[0] if h.watch_out else ""
        others = [o.name for o in options if o not in hidden]
        tail = f" Safer options: {', '.join(others)}." if others else ""
        return f"{h.name} is not recommended for you on this date. {reason}.{tail}"
    if not options:
        return "No trips match these filters."
    best = options[0]
    if best.verdict == "go":
        return f"Best match: {best.name}. Conditions look favourable."
    reason = best.watch_out[0] if best.watch_out else ""
    if best.verdict == "caution":
        return f"Best match: {best.name}, with caution. {reason}."
    return f"Nothing suitable on this date: {best.name} is not recommended. {reason}."


def plan(req: PlanRequest) -> PlanResponse:
    profile = {"fitness": req.fitness, "experience": req.experience,
               "equipment": req.equipment, "transport": req.transport}
    understood = RequestUnderstood(
        activity=req.activity, start=req.start or "Rome", area=req.near, date=req.date,
        distance_km_min=req.distance_km_min, distance_km_max=req.distance_km_max,
        fitness=req.fitness, experience=req.experience, equipment=req.equipment, transport=req.transport,
        min_days=req.min_days, max_days=req.max_days,
    )
    start_name = "Rome" if places.is_rome(req.start or "Rome") else req.start
    assumptions = [f"Leaving from {start_name} at {LEAVE_AT}"]
    notes: list[str] = []
    if req.free_text and req.free_text.strip():
        notes.append("This answer uses only the form fields. Understanding free text needs the AI agent.")

    found = tools.find_trips(
        activity=req.activity, date=req.date, profile=profile, near=req.near, start=req.start,
        distance_km_min=req.distance_km_min, distance_km_max=req.distance_km_max,
        max_travel_minutes=req.max_travel_minutes, min_days=req.min_days, max_days=req.max_days,
    )
    if "error" in found:
        return PlanResponse(summary=f"Couldn't plan this trip: {found['error']}.",
                            request_understood=understood, assumptions=assumptions,
                            notes=notes + [found["hint"]], disclaimer=DISCLAIMER, generated_by="stub")

    if found.get("query", {}).get("near_resolved"):
        understood.area = found["query"]["near_resolved"]["name"]

    trips = list(found["trips"])
    hidden_trips: list[dict] = []
    # If the area only has trips above the person's level, explain them (and their safer
    # alternatives) instead of answering "nothing found".
    if req.near and not trips and found.get("hidden_above_experience"):
        for tid in found["hidden_above_experience"][: MAX_OPTIONS - len(trips)]:
            t = _option_from_assessment(tid, req, profile)
            if t:
                hidden_trips.append(t)
        shown = {t["trip_id"] for t in trips} | {t["trip_id"] for t in hidden_trips}
        for t in hidden_trips:
            for alt_id in t["alternatives"]:
                if alt_id not in shown and len(trips) + len(hidden_trips) < MAX_OPTIONS:
                    alt = _option_from_assessment(alt_id, req, profile)
                    if alt:
                        trips.append(alt)
                        shown.add(alt_id)
        if hidden_trips:
            notes.append("The trips in this area are above your experience level. They're shown so "
                         "you can see why they aren't recommended, next to safer options.")

    # Safest first, then best match.
    ranked = sorted(trips + hidden_trips, key=lambda t: (VERDICT_ORDER[t["verdict"]], -t["match_score"]))
    options = [_option(t, req, profile) for t in ranked[:MAX_OPTIONS]]
    if any(t.get("overnight_before") for t in ranked[:MAX_OPTIONS]):
        assumptions.append(f"For trips far away: you sleep nearby the night before and start walking "
                           f"at {START_AFTER_OVERNIGHT}")
    if req.max_days > 1:
        assumptions.append("Treks start on the date you picked and are judged day by day")
    hidden_options = [o for o in options if o.trip_id in {t["trip_id"] for t in hidden_trips}]

    questions = []
    if not options:
        questions.append("Would a bigger area, a longer distance or a different day work for you?")

    return PlanResponse(
        summary=_summary(options, hidden_options, found.get("osm_routes", []), understood.area),
        request_understood=understood,
        assumptions=assumptions,
        options=options,
        notes=notes + found.get("notes", []),
        questions_for_user=questions,
        disclaimer=DISCLAIMER,
        generated_by="stub",
    )
