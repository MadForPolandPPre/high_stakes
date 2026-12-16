"""Core data models used by the tools, the MCP server and the web backend."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Activity = Literal["hiking", "city"]
Fitness = Literal["low", "medium", "high"]
Experience = Literal["beginner", "intermediate", "experienced", "expert_alpine"]
Transport = Literal["car", "public_transport"]
Verdict = Literal["go", "caution", "not_recommended"]
# verified: walked or checked by the team; source_checked: numbers checked against a published
# page (link in `sources`); draft: not checked yet (never better than "caution").
CheckStatus = Literal["verified", "source_checked", "draft"]
Zone = Literal["Alps", "North", "Centre", "South", "Islands"]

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


class Stage(BaseModel):
    """One day of a multi-day trek. lat/lon is where the day ends (used for its weather)."""

    day: int = Field(ge=1)
    name: str
    distance_km: float = Field(gt=0)
    ascent_m: float = Field(ge=0)
    max_elevation_m: float
    lat: float | None = None
    lon: float | None = None
    overnight: str | None = None


class Trip(BaseModel):
    """One curated trip from data/trips.json. Multi-day treks have days > 1 and one stage per day."""

    id: str
    name: str
    activity: Activity
    area: str
    region: str = "Lazio"
    zone: Zone = "Centre"
    island: str | None = None  # "Sicily", "Sardinia", "Elba", "Capri"...: reached by ferry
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
    travel_from_rome_min: TravelTimes | None = None  # curated times; otherwise estimated
    public_transport_note: str = ""
    water_on_route: bool | None = None
    best_months: list[int]
    highlights: list[str]
    description: str
    links: list[str] = Field(default_factory=list)
    verified: bool = False
    verify_notes: str = ""
    check_status: CheckStatus | None = None
    sources: list[str] = Field(default_factory=list)
    days: int = Field(default=1, ge=1)
    stages: list[Stage] = Field(default_factory=list)
    relies_on_huts: bool = False

    @model_validator(mode="after")
    def _check(self) -> "Trip":
        if self.verified:
            self.check_status = "verified"
        elif self.check_status is None:
            self.check_status = "draft"
        if self.check_status == "source_checked" and not self.sources:
            raise ValueError(f"{self.id}: source_checked needs at least one link in `sources`")
        if self.days > 1:
            if [s.day for s in self.stages] != list(range(1, self.days + 1)):
                raise ValueError(f"{self.id}: a {self.days}-day trek needs stages for days 1..{self.days}")
        elif self.stages:
            raise ValueError(f"{self.id}: stages are only for multi-day treks (days > 1)")
        return self

    @property
    def trusted(self) -> bool:
        """Data good enough to reach a "go" verdict."""
        return self.check_status in ("verified", "source_checked")

    @property
    def multi_day(self) -> bool:
        return self.days > 1

    @property
    def longest_day_km(self) -> float:
        return max((s.distance_km for s in self.stages), default=self.distance_km)

    @property
    def hardest_day_ascent_m(self) -> float:
        return max((s.ascent_m for s in self.stages), default=self.ascent_m)


class Place(BaseModel):
    """A named place we can search around (town or area)."""

    name: str
    aliases: list[str] = Field(default_factory=list)
    lat: float
    lon: float
