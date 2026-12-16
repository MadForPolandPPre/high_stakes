"""Shared contract between the web form, the stub planner and the LLM agent.

Do not rename fields without telling the team: the Gemini agent is coded
against these names. Run `python -m highstakes.contract` to regenerate
plan_response.schema.json after any change.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from highstakes.models import Activity, Experience, Fitness, Transport, Verdict


class PlanRequest(BaseModel):
    free_text: str | None = None
    activity: Activity
    start: str = "Rome"
    near: str | None = None
    date: str = Field(description="YYYY-MM-DD, Europe/Rome")
    distance_km_min: float = 0
    distance_km_max: float = 15
    fitness: Fitness = "medium"
    experience: Experience = "beginner"
    equipment: list[str] = Field(default_factory=list)
    transport: Transport = "car"
    max_travel_minutes: int | None = None
    min_days: int = Field(default=1, ge=1, le=30, description="1/1 = day trips; more for multi-day treks")
    max_days: int = Field(default=1, ge=1, le=30)
    today: str = Field(description="Server date YYYY-MM-DD, so the LLM can resolve 'tomorrow'")


class GearItem(BaseModel):
    item: str
    why: str
    owned: bool | None = None  # optional: True/False when it maps to the person's equipment


class Gear(BaseModel):
    essential: list[GearItem] = Field(default_factory=list)
    recommended: list[GearItem] = Field(default_factory=list)
    technical: list[GearItem] = Field(default_factory=list)


class Stats(BaseModel):
    distance_km: float | None = None
    ascent_m: float | None = None
    est_hours: float | None = None
    difficulty: str | None = None
    travel_minutes: int | None = None
    travel_mode: Transport | None = None
    travel_note: str | None = None
    days: int = 1


class DayPlan(BaseModel):
    """One day of a multi-day trek."""
    day: int
    date: str
    name: str
    distance_km: float
    ascent_m: float
    est_hours: float
    overnight: str | None = None
    verdict: Verdict
    weather: str


class Weather(BaseModel):
    available: bool = False
    label: str | None = None
    temp_min_c: float | None = None
    temp_max_c: float | None = None
    precip_prob_pct: float | None = None
    wind_gust_kmh: float | None = None
    sunrise: str | None = Field(default=None, description="HH:MM")
    sunset: str | None = Field(default=None, description="HH:MM")


class Option(BaseModel):
    trip_id: str
    name: str
    verified: bool
    check_status: Literal["verified", "source_checked", "draft"] = "draft"
    region: str | None = None
    match_score: int = Field(ge=0, le=100)
    verdict: Verdict
    why_it_fits: list[str]
    watch_out: list[str]
    stats: Stats
    weather: Weather
    gear: Gear
    missing_required: list[str] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)
    day_plan: list[DayPlan] = Field(default_factory=list)


class RequestUnderstood(BaseModel):
    activity: Activity
    start: str
    area: str | None = None
    date: str
    distance_km_min: float
    distance_km_max: float
    fitness: Fitness
    experience: Experience
    equipment: list[str]
    transport: Transport
    min_days: int = 1
    max_days: int = 1


class PlanResponse(BaseModel):
    summary: str
    request_understood: RequestUnderstood
    assumptions: list[str] = Field(default_factory=list)
    options: list[Option] = Field(default_factory=list, max_length=3)
    notes: list[str] = Field(default_factory=list)
    questions_for_user: list[str] = Field(default_factory=list, max_length=2)
    disclaimer: str
    generated_by: Literal["llm", "stub"]


DISCLAIMER = (
    "High Stakes gives guidance, not guarantees. Conditions change, so check them on the day. "
    "In winter mountains, check the Meteomont avalanche bulletin. Emergency: 112."
)

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "plan_response.schema.json"


def export_schema(path: Path = SCHEMA_PATH) -> Path:
    path.write_text(json.dumps(PlanResponse.model_json_schema(), indent=2) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    print(f"Wrote {export_schema()}")
