"""High Stakes MCP server.

Run it:
    python mcp_server/server.py                      # stdio (Claude Desktop, MCP Inspector)
    python mcp_server/server.py --http --port 8000   # streamable HTTP at http://127.0.0.1:8000/mcp

The tools are thin wrappers over highstakes/tools.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Literal

# Let `python mcp_server/server.py` work from any folder (Claude Desktop starts it elsewhere).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from highstakes import tools  # noqa: E402
from highstakes.models import Profile  # noqa: E402

mcp = MCPServer(
    name="High Stakes",
    instructions=(
        "Tools for planning hikes across Italy (Alps, Apennines, the south and the islands), from day "
        "hikes to multi-day hut treks, plus day trips around Rome. People can start from any Italian town. "
        "Workflow: find_trips once (min_days/max_days for treks; near or region for an area), then "
        "assess_trip and get_gear_list for each option you present (max 3). list_trips shows what the "
        "catalogue covers. Facts, scores and verdicts come from these tools: never invent trails, distances "
        "or weather, and never upgrade a verdict. In winter mountains, mention missing technical "
        "gear, a lower route or a certified guide, and the Meteomont avalanche bulletin. "
        "The person makes the final call. Emergency number in Italy: 112."
    ),
)


@mcp.tool(structured_output=True)
def find_trips(
    activity: Literal["hiking", "city"],
    date: str,
    profile: Profile | None = None,
    near: str | None = None,
    start: str = "Rome",
    distance_km_min: float = 0,
    distance_km_max: float = 15,
    max_travel_minutes: int | None = None,
    radius_km: float = 20,
    region: str | None = None,
    min_days: int = 1,
    max_days: int = 1,
) -> dict[str, Any]:
    """Find and rank trips that match a person's request. Call this first.

    Args:
        activity: "hiking" or "city".
        date: Day of the trip, YYYY-MM-DD (Europe/Rome).
        profile: fitness (low|medium|high), experience (beginner|intermediate|experienced|
            expert_alpine), equipment owned, transport (car|public_transport).
        near: A town or area to search around ("Cortina", "Tivoli"), or an area name used in the
            catalogue ("Dolomites", "Cinque Terre"), a region ("Sicily") or a zone ("Alps").
            Omit to search all of Italy.
        start: Any Italian town the person leaves from (default Rome), used for travel time.
            Car times are estimated; islands add ferry notes.
        distance_km_min: Shortest acceptable distance in km (walking distance for city trips).
            For multi-day treks it applies to the longest day.
        distance_km_max: Longest acceptable distance in km (per day for treks).
        max_travel_minutes: Optional limit on one-way travel time.
        radius_km: How far from `near` to search, in km (default 20, max 200).
        region: Optional Italian region or zone: Aosta Valley, Piedmont, Lombardy,
            Trentino-Alto Adige, Veneto, ... Sicily, Sardinia; or Alps, North, Centre, South, Islands.
        min_days, max_days: Length of the trip in days. 1/1 (default) = day trips only;
            e.g. 2/7 for treks with hut nights.

    Returns up to 5 trips sorted by match_score (0-100). Each has a verdict
    (go | caution | not_recommended), reasons, warnings, stats, check_status and, for
    treks, day_plans (one per day, each with its own weather and verdict). Trips above
    the person's experience are hidden and counted in `excluded`. `notes` explains
    what was hidden or unknown. Use trip_id with get_trip_details.
    """
    return tools.find_trips(
        activity=activity, date=date, profile=profile, near=near, start=start,
        distance_km_min=distance_km_min, distance_km_max=distance_km_max,
        max_travel_minutes=max_travel_minutes, radius_km=radius_km,
        region=region, min_days=min_days, max_days=max_days,
    )


@mcp.tool(structured_output=True)
def list_trips(
    region: str | None = None,
    activity: Literal["hiking", "city"] | None = None,
    min_days: int = 1,
    max_days: int = 30,
) -> dict[str, Any]:
    """Browse the curated catalogue: what High Stakes covers, without weather or verdicts.

    Args:
        region: Optional region ("Sicily"), zone ("Alps", "South") or area name ("Dolomites").
        activity: Optional "hiking" or "city".
        min_days, max_days: Trip length in days (1/1 = day trips; 2/30 = treks only).

    Returns compact entries (trip_id, name, region, days, distance, climb, top elevation,
    grade, best months, check_status) and how many trips each region has. To judge a
    trip for a person and a date, use find_trips or assess_trip.
    """
    return tools.list_trips(region=region, activity=activity, min_days=min_days, max_days=max_days)


@mcp.tool(structured_output=True)
def get_trip_details(trip_id: str) -> dict[str, Any]:
    """Get the full record of one trip: description, highlights, difficulty explained,
    public transport notes, time estimates for each fitness level, a map link, the
    sources the data was checked against, and for treks every stage (distance, climb,
    highest point, hut for the night).

    Args:
        trip_id: An id from find_trips or list_trips, e.g. "tivoli-monte-catillo".

    check_status: verified (checked on the ground), source_checked (checked against the
    pages in `sources`) or draft (unchecked: tell the person to double-check it).
    """
    return tools.get_trip_details(trip_id)


@mcp.tool(structured_output=True)
def get_weather(lat: float, lon: float, date: str, elevation_m: float | None = None) -> dict[str, Any]:
    """Daily weather for any place (Open-Meteo): label, min/max temperature, chance of
    precipitation, max wind gusts, snowfall, snow depth, freezing level, sunrise, sunset.
    Only needed for places that are not in find_trips results.

    Args:
        lat, lon: Coordinates.
        date: YYYY-MM-DD (Europe/Rome). The forecast covers about 16 days.
        elevation_m: Height to compute the weather for (e.g. a summit). Optional.

    If `available` is false, there is no forecast (see `reason`): say so, don't guess.
    """
    return tools.get_weather(lat, lon, date, elevation_m)


@mcp.tool(structured_output=True)
def assess_trip(
    trip_id: str,
    date: str,
    profile: Profile | None = None,
    start: str = "Rome",
) -> dict[str, Any]:
    """Judge one trip for one person on one day. Use it for each option you present,
    and when the person asks about a specific trip by name.

    Args:
        trip_id: An id from find_trips, e.g. "terminillo-summit".
        date: YYYY-MM-DD (Europe/Rome).
        profile: fitness, experience, equipment owned, transport (same as find_trips).
        start: Where the person leaves from (default Rome).

    Returns the verdict (go | caution | not_recommended) with verdict_reasons, a score
    breakdown where every number has a reason, estimated hours, a daylight plan
    (finish time vs sunset), snow on route, weather, and safer_alternatives when the
    verdict is not_recommended. For a multi-day trek, `date` is the first day and
    day_plans judges every day with its own forecast; the trek's verdict is its worst day.
    Copy the verdict exactly: never upgrade it.
    """
    return tools.assess_trip(trip_id, date, profile, start)


@mcp.tool(structured_output=True)
def get_gear_list(
    trip_id: str,
    date: str,
    profile: Profile | None = None,
    start: str = "Rome",
) -> dict[str, Any]:
    """What to bring for one trip on one day, based on season, weather at the highest
    point, duration, daylight and the person's equipment.

    Args:
        trip_id: An id from find_trips.
        date: YYYY-MM-DD (Europe/Rome).
        profile: Same as find_trips; `equipment` is used to mark items as owned.
        start: Where the person leaves from (default Rome).

    For treks the list covers every day (worst forecast of the trip) plus hut gear.
    Returns essential / recommended / technical lists of {item, why, owned?}.
    Technical items need training. `missing_required` lists technical items the
    person doesn't own: name them and suggest a lower route or a certified guide.
    """
    return tools.get_gear_list(trip_id, date, profile, start)


def main() -> None:
    parser = argparse.ArgumentParser(description="High Stakes MCP server")
    parser.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.http:
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
