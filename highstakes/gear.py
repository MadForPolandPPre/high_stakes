"""Gear list engine: data/gear_rules.json + trip + weather + person -> checklist.

Each rule says when it applies (all conditions must hold) and which items it
adds. Matching rules are merged; if an item appears in several categories the
strongest wins (technical > essential > recommended).
"""

from __future__ import annotations

import json
import math
from datetime import date as Date
from functools import lru_cache

from highstakes.models import Profile, Trip
from highstakes.scoring import Assessment
from highstakes.trips import DATA_DIR

CATEGORY_RANK = {"recommended": 0, "essential": 1, "technical": 2}


@lru_cache(maxsize=1)
def load_rules() -> tuple[dict, ...]:
    return tuple(json.loads((DATA_DIR / "gear_rules.json").read_text(encoding="utf-8")))


def build_context(trip: Trip, on_date: Date, a: Assessment) -> dict:
    w = a.weather if (a.weather is not None and a.weather.available) else None
    hot = w is not None and w.temp_max_c is not None and w.temp_max_c >= 26
    # Treks: water for the longest day (refill at huts and springs).
    water = max(0.5, math.ceil(0.5 * a.est_hours * (1.5 if hot else 1.0) * 2) / 2)
    return {
        "activity": trip.activity,
        "month": on_date.month,
        "max_elevation_m": trip.max_elevation_m,
        "temp_min_c": w.temp_min_c if w else None,
        "temp_max_c": w.temp_max_c if w else None,
        "precip_prob": w.precip_prob_pct if w else None,
        "snow_on_route": a.snow_on_route,
        "est_hours": a.est_hours,
        "daylight_margin_h": a.daylight.get("margin_h") if a.daylight.get("available") else None,
        "difficulty": trip.difficulty,
        "exposed_or_steep": trip.exposed_or_steep,
        "outdoor_share": trip.outdoor_share,
        "no_forecast": w is None,
        "days": trip.days,
        "relies_on_huts": trip.relies_on_huts,
        # values used inside item texts
        "water_l": f"{water:g}",
        "hours": f"{a.est_hours:g}",
        "tmin": f"{w.temp_min_c:.0f}" if w and w.temp_min_c is not None else "?",
        "tmax": f"{w.temp_max_c:.0f}" if w and w.temp_max_c is not None else "?",
        "precip": f"{w.precip_prob_pct:.0f}" if w and w.precip_prob_pct is not None else "?",
        "max_elev": f"{trip.max_elevation_m:.0f}",
        "sunset": a.daylight.get("sunset", "?"),
    }


def _above(value, limit) -> bool:
    return value is not None and value >= limit


def rule_matches(when: dict, ctx: dict) -> bool:
    checks = {
        "activity": lambda v: ctx["activity"] == v,
        "months": lambda v: ctx["month"] in v,
        "min_max_elevation_m": lambda v: ctx["max_elevation_m"] >= v,
        "temp_min_below_c": lambda v: ctx["temp_min_c"] is not None and ctx["temp_min_c"] < v,
        "temp_max_above_c": lambda v: _above(ctx["temp_max_c"], v),
        "precip_prob_above": lambda v: _above(ctx["precip_prob"], v),
        "snow_on_route": lambda v: ctx["snow_on_route"] is v,
        "est_hours_above": lambda v: ctx["est_hours"] > v,
        "daylight_margin_below_h": lambda v: ctx["daylight_margin_h"] is not None and ctx["daylight_margin_h"] < v,
        "difficulty_in": lambda v: ctx["difficulty"] in v,
        "exposed_or_steep": lambda v: ctx["exposed_or_steep"] is v,
        "outdoor_share_above": lambda v: ctx["outdoor_share"] >= v,
        "no_forecast": lambda v: ctx["no_forecast"] is v,
        "days_above": lambda v: ctx["days"] > v,
        "relies_on_huts": lambda v: ctx["relies_on_huts"] is v,
    }
    for key, value in when.items():
        if key not in checks:
            raise ValueError(f"Unknown condition {key!r} in gear_rules.json")
        if not checks[key](value):
            return False
    return True


def gear_list(trip: Trip, on_date: Date, profile: Profile, a: Assessment) -> dict:
    """Return {"essential": [...], "recommended": [...], "technical": [...],
    "missing_required": [...], "rules_applied": [...]}."""
    ctx = build_context(trip, on_date, a)
    chosen: dict[str, dict] = {}
    applied = []
    for rule in load_rules():
        if not rule_matches(rule["when"], ctx):
            continue
        applied.append(rule["id"])
        for raw in rule["items"]:
            item = {**raw, "item": raw["item"].format(**ctx), "why": raw["why"].format(**ctx)}
            name = item["item"]
            old = chosen.get(name)
            if old is None or CATEGORY_RANK[item["category"]] > CATEGORY_RANK[old["category"]]:
                chosen[name] = item

    out: dict[str, list] = {"essential": [], "recommended": [], "technical": []}
    missing = []
    for item in chosen.values():
        entry = {"item": item["item"], "why": item["why"]}
        if item.get("equipment"):
            entry["owned"] = profile.owns(item["equipment"])
        out[item["category"]].append(entry)
        if item["category"] == "technical" and item.get("equipment") and not profile.owns(item["equipment"]):
            missing.append(item["item"])
    return {**out, "missing_required": missing, "rules_applied": applied}
