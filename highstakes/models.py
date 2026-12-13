"""Core data models used by the tools, the MCP server and the web backend."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Activity = Literal["hiking", "city"]
Fitness = Literal["low", "medium", "high"]
Experience = Literal["beginner", "intermediate", "experienced", "expert_alpine"]
Transport = Literal["car", "public_transport"]
Verdict = Literal["go", "caution", "not_recommended"]

EQUIPMENT = (
    "hiking_boots",
    "trekking_poles",
    "rain_jacket",
    "warm_layers",
    "headlamp",
    "microspikes",
    "crampons",
    "ice_axe",
    "helmet",
)


class Profile(BaseModel):
    """Who is going: fitness, experience, gear they own and how they travel."""

    fitness: Fitness = "medium"
    experience: Experience = "beginner"
    equipment: list[str] = Field(
        default_factory=list,
        description="Gear the person owns. Allowed: " + ", ".join(EQUIPMENT),
    )
    transport: Transport = "car"

    @field_validator("equipment")
    @classmethod
    def _normalise_equipment(cls, items: list[str]) -> list[str]:
        # Lenient on purpose: unknown items are kept here and reported by the tools,
        # so an agent typing "Ice axe" or "boots" doesn't get a hard error.
        return sorted({i.strip().lower().replace(" ", "_").replace("-", "_") for i in items if i.strip()})

    def unknown_equipment(self) -> list[str]:
        return [i for i in self.equipment if i not in EQUIPMENT]

    def owns(self, item: str) -> bool:
        return item in self.equipment


class TravelTimes(BaseModel):
    """Minutes from central Rome. None means not practical / unknown."""

    car: int | None = None
    public_transport: int | None = None


class Trip(BaseModel):
    """One curated trip from data/trips.json."""

    id: str
    name: str
    activity: Activity
    area: str
    lat: float
    lon: float
    distance_km: float
    ascent_m: float
    max_elevation_m: float
    difficulty: Literal["T", "E", "EE", "EEA", "easy", "moderate"]
    loop: bool
    exposed_or_steep: bool
    outdoor_share: float = Field(ge=0, le=1)
    visit_hours: float | None = None
    travel_from_rome_min: TravelTimes
    public_transport_note: str
    water_on_route: bool | None = None
    best_months: list[int]
    highlights: list[str]
    description: str
    links: list[str] = Field(default_factory=list)
    verified: bool = False
    verify_notes: str = ""


class Place(BaseModel):
    """A named place we can search around (town or area)."""

    name: str
    aliases: list[str] = Field(default_factory=list)
    lat: float
    lon: float
