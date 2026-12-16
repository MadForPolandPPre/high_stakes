# High Stakes: build prompt for Claude Code

## Context
We're a student team (3–4 people) at lablab.ai's AGENT STACK 48 hackathon, **Tools & Toolkits for AI Agents** track. Deadline: **Sunday 13 December 2026, 17:00 (Rome time)**, so we have less than 24 hours. The goal is a small product that works flawlessly in a live demo. We want fewer features and zero crashes.

Judges look for:
- a clearly defined human need
- working agent technology
- human decision-making that is preserved
- a real improvement over existing approaches
- a realistic path to adoption

## The product
**High Stakes** is an MCP server that gives any AI agent reliable tools for planning day trips (hikes and city trips) around Rome and Lazio. It comes with a no-login web form that uses it.

Example request: *"I want to hike around Tivoli, 0–10 km, tomorrow. Medium fitness, beginner, I have hiking boots and a rain jacket."*

High Stakes answers with up to 3 options. Each option has:
- a match score (0–100) and the reasons behind it
- that day's weather at that place and elevation
- the estimated walking time and how much daylight will be left
- a verdict (**go / caution / not recommended**) with reasons
- a gear list based on season, weather, elevation, duration and the person's experience. A city trip might need water, cash and comfortable shoes. Terminillo in December needs warm layers, a hat and gloves, plus crampons, an ice axe and a helmet, but only for trained people.

**Core design rule:** deterministic Python code produces every fact, score, verdict and gear list. The LLM only interprets the request and explains the results. The person always makes the final call. This rule is what makes the product reliable, and it's our main pitch. A generic chatbot invents trails. Route apps like Komoot, AllTrails and Wikiloc show routes, but they don't combine weather, personal fitness, gear and safety into one decision.

## Architecture
```
Web form (no login) ──POST /api/plan──► FastAPI backend
                                          ├─ AGENT_MODE=llm  → teammate's Gemini 4 Argon agent ──MCP──┐
                                          └─ AGENT_MODE=stub → stub planner (no LLM, imports core) ─┐ │
                                                                                                    ▼ ▼
Claude Desktop / any MCP client ──────────MCP──────────────────────────────► High Stakes MCP server + highstakes/ core
                                                                               ├─ data/trips.json (curated, ~25 trips)
                                                                               ├─ data/gear_rules.json
                                                                               ├─ Open-Meteo (weather)
                                                                               ├─ Nominatim (geocoding)
                                                                               └─ Overpass / OpenStreetMap (fallback routes)
```

Who builds what:
- **You (Claude Code)** build everything in this repo: the MCP server, data, scoring, gear rules, web form, backend, stub planner, tests and README.
- **A teammate** builds the LLM agent with Gemini 4 Argon in `web/agent_adapter.py`. It connects to the MCP server and must return the exact `PlanResponse` defined below. You only create that file as a placeholder. The stub planner keeps the web form working until the agent is ready. It is also the automatic fallback if the LLM fails or times out during the demo.

## Tech stack
- Python 3.11+, the official MCP Python SDK (`mcp` 2.x, using `MCPServer` from `mcp.server.mcpserver`; FastMCP was renamed in 2.x), `httpx`, `pydantic` v2, `fastapi`, `uvicorn`, `pytest`.
- Frontend: one static HTML page with vanilla JS and CSS. No framework and no build step.
- No database, no login, no paid APIs. The MCP server needs no API keys.
- The MCP server runs with both transports: **stdio** (for Claude Desktop) and **streamable HTTP** (for the web backend). A CLI flag picks the transport.

## External data (all free)
- **Open-Meteo forecast API**
  - Daily: temperature min/max, precipitation probability and sum, WMO weather code, max wind gusts, snowfall, sunrise and sunset. Hourly: freezing level and snow depth.
  - Use `timezone=Europe/Rome`. For mountain trips, pass the `elevation` parameter set to the trip's highest point, and use `past_days=3` to see recent snowfall.
  - The forecast covers about 16 days. Past that range, return "no forecast available" instead of guessing.
- **Nominatim** (OpenStreetMap geocoding): send a descriptive User-Agent, make at most 1 request per second, and cache the results.
- **Overpass API** (OpenStreetMap): use it only as a fallback, to find `route=hiking` relations near a place when the curated set has fewer than 2 matches. Read `name`, `distance`, `ascent` and `cai_scale`/`sac_scale` when they're present.
- **Caching:** cache every external response in memory and on disk. Add a `DEMO_MODE=1` environment variable that serves recorded fixtures from `fixtures/`, so the demo works with no internet.

## Repo layout
```
high_stakes/
  highstakes/              # core logic, no MCP or web code in here
    models.py             # pydantic models: Profile, Trip, WeatherDay, ...
    contract.py           # PlanRequest, PlanResponse (shared with teammate)
    trips.py              # load and filter curated trips
    weather.py            # Open-Meteo client + WMO code → label
    places.py             # Nominatim + Overpass fallback
    scoring.py            # filters, score, time estimate, daylight, verdict
    gear.py               # rule engine over gear_rules.json
    cache.py              # memory/disk cache + DEMO_MODE fixtures
  mcp_server/server.py    # MCPServer: 5 tools, thin wrappers over highstakes/
  web/
    app.py                # FastAPI: GET / (form), POST /api/plan
    stub_planner.py       # PlanRequest → PlanResponse with no LLM
    agent_adapter.py      # placeholder for the teammate's Gemini agent
    static/index.html, app.js, style.css
  data/trips.json, gear_rules.json, VERIFY.md
  fixtures/               # recorded API responses for the offline demo
  tests/
  plan_response.schema.json   # JSON Schema exported from PlanResponse
  README.md
```

## MCP tools (6: the original 5, plus list_trips added with the Italy-wide catalogue)
Rules for every tool:
- Write the docstring for an AI agent: say when to use the tool and what it returns.
- Use typed parameters and return JSON-serialisable output.
- Never raise an error to the client. Return `{"error": "...", "hint": "..."}` instead.
- Dates are `YYYY-MM-DD` in Europe/Rome time.

`Profile` = `{fitness: "low"|"medium"|"high", experience: "beginner"|"intermediate"|"experienced"|"expert_alpine", equipment: [str], transport: "car"|"public_transport"}`
Equipment values: `hiking_boots, trekking_poles, rain_jacket, warm_layers, headlamp, microspikes, crampons, ice_axe, helmet`.

1. **`find_trips(activity, date, profile, near=None, start="Rome", distance_km_min=0, distance_km_max=15, max_travel_minutes=None, radius_km=20)`**
   Searches the curated trips first, then the OSM fallback if there are fewer than 2 matches. It scores the trips and returns the top 5. Each result has `trip_id, name, verified, source ("curated"|"osm"), match_score, verdict, reasons[], warnings[], stats, weather_summary`. The response also has `notes[]`, for example "No curated trips within 25 km of Florence; showing unverified OpenStreetMap routes", or "3 trips hidden because they are above your experience level".
2. **`get_trip_details(trip_id)`**: the full trip record plus an OpenStreetMap map link.
3. **`get_weather(lat, lon, date, elevation_m=None)`**: a daily summary with a label, temperature min/max, precipitation probability and sum, max gusts, snowfall, snow depth, freezing level, sunrise and sunset. If the date is past the forecast range or in the past, return `available: false` with a reason.
4. **`assess_trip(trip_id, date, profile)`**: the verdict plus a score breakdown, with a reason for each component. Also returns the estimated hours, the daylight margin and the latest sensible start time. It evaluates any trip, even one above the person's level (it just returns not_recommended with reasons). This way a user who asks about Terminillo by name gets an honest answer.
5. **`get_gear_list(trip_id, date, profile)`**: returns `{essential: [], recommended: [], technical: []}`, where each item is `{item, why}`. Also returns `missing_required: []`, the technical items the trip needs that the profile doesn't own.

## Data

### data/trips.json (the core asset)
About 25 trips around Rome and Lazio: about 15 hikes and about 10 city trips.

These must be included because the demo uses them:
- Hikes: a short hike near Tivoli (e.g. Monte Catillo), Monte Gennaro, the Monte Terminillo summit, Monte Navegna (Rieti), a lakes walk in the Castelli Romani, Monte Soratte.
- City trips: Tivoli (Villa d'Este / Villa Adriana), Orvieto, Civita di Bagnoregio, Ostia Antica, the Castelli Romani towns.

Fields:
```
id, name, activity ("hiking"|"city"), area, lat, lon (trailhead or town centre),
distance_km, ascent_m, max_elevation_m,
difficulty  (hikes: CAI scale "T"|"E"|"EE"|"EEA"; city: "easy"|"moderate"),
loop (bool), exposed_or_steep (bool: ridges or steep slopes that turn dangerous with snow, ice or wind),
outdoor_share (0–1, city trips: how much of the visit is outdoors),
visit_hours (city trips), travel_from_rome_min {car, public_transport}, public_transport_note,
water_on_route (bool|null), best_months [1–12], highlights [str], description (2 sentences),
links [str], verified (bool), verify_notes
```

**Never present guessed numbers as facts.** Draft every field, but set `"verified": false` on every trip. Also write `data/VERIFY.md`: a checklist of each trip and the fields a person must check against OpenStreetMap, Waymarked Trails, CAI or official sites. Unverified trips must show an "unverified" warning in the tool output and an **Unverified** badge in the UI. The demo scenarios use only trips the team has verified.

### data/gear_rules.json
Store the rules as data: `{id, when: {conditions}, items: [{item, category, why}]}`.

Condition keys: `activity, months, min_max_elevation_m, temp_min_below_c, temp_max_above_c, precip_prob_above, snow_on_route, est_hours_above, daylight_margin_below_h, difficulty_in, exposed_or_steep, outdoor_share_above`.

The engine merges all matching rules and removes duplicate items. When the same item appears in more than one category, the highest category wins.

Starter rules (encode all of them):
- **Every trip:** water (about 0.5 L per hour of activity, more when it's hot; compute the amount and print it), a charged phone, ID.
- **City:** comfortable shoes, cash for small shops, tickets and bars, a power bank. Add a reminder to check opening days, since many Italian museums close on Mondays. If rain is likely: an umbrella, and favour indoor sights.
- **Every hike:** hiking shoes or boots, a small backpack, snacks, an offline map or downloaded GPX, a basic first-aid kit, a windproof layer.
- **Cold** (min below 5 °C, or max elevation of 1500 m or more from November to April): a warm layer, hat, gloves.
- **Rain:** probability of 30% or more: a rain jacket and backpack cover. 60% or more: spare socks too.
- **Heat** (max of 26 °C or more): a sun hat, sunscreen, extra water, an early start.
- **Long day** (more than 5 h) **or a daylight margin under 2 h:** a headlamp.
- **Snow on route** (as defined in Scoring): gaiters, poles and microspikes (recommended). If the trip is also `exposed_or_steep`: crampons, an ice axe and a helmet as **technical** items, with the note "only with training. Otherwise choose a lower route or go with a certified guide (guida alpina)". Also add "check the Meteomont avalanche bulletin".
- **EEA (via ferrata):** a helmet, harness and via ferrata set, all technical, training required.

## Scoring (highstakes/scoring.py)
Scoring is deterministic. Every number comes with a reason string that the UI can show.

**Hard filters** (in `find_trips` only; count the excluded trips in `notes`): wrong activity, outside the radius, travel time above the maximum, or difficulty above the person's experience:

| experience | allowed difficulty |
|---|---|
| beginner | T, and E only if the ascent is 600 m or less |
| intermediate | T, E |
| experienced | T, E, EE |
| expert_alpine | all |

**Estimated time.** For hikes: `hours = (distance_km / 4 + ascent_m / 500) × f`, where f is 1.3 for low fitness, 1.0 for medium and 0.85 for high. For city trips, use `visit_hours`. Always label it as an estimate.

**Snow on route** is true if, at the trip's max elevation:
- there is snow depth above 0, or
- there was snowfall on the date or in the 3 days before, or
- precipitation is expected with the freezing level below the max elevation.

Outside the forecast range, assume snow on route from November to April for trips at 1500 m or higher, and label it as a seasonal assumption.

**Daylight.** Assume the person leaves the start point at 08:00:
- arrival = 08:00 + travel time
- end = arrival + estimated hours
- margin = sunset − end

Also output the latest sensible start, which is sunset − estimated hours − 1 h. In December, Rome's sunset is around 16:40, so this check matters.

**Score (0–100):**
- distance fit: 25
- difficulty vs fitness and experience: 25 (for city trips, use walking load instead)
- weather: 30
- travel time: 10
- daylight: 10

Give partial credit, not just pass/fail. For example, a distance 10% outside the range gets half the points.

**The verdict is the worst result among these checks:**
- **not_recommended:** a thunderstorm (WMO codes 95–99) on an exposed route; gusts of 80 km/h or more above 1000 m; snow on route plus `exposed_or_steep` while the person lacks crampons, an ice axe or a helmet, or has experience below expert_alpine; a daylight margin below 0; difficulty above the person's experience (only reachable through `assess_trip`).
- **caution:** a precipitation probability of 60% or more; gusts of 50 km/h or more above 1000 m; a max temperature of 32 °C or more; any snow on route; a daylight margin under 1 h; an unverified trip; no forecast available.
- **go:** everything else.

For city trips, rain lowers the weather score in proportion to `outdoor_share`. A temperature of 32 °C or more means caution for trips with `outdoor_share` above 0.5.

## Web form (web/static)
One page. It must be mobile-friendly, in English and accessible: labels on every field, usable with a keyboard, and verdicts shown as text plus colour, never colour alone.

**Fields:**
- activity (Hiking / City trip)
- leaving from (default "Rome")
- area (e.g. "Tivoli")
- date (default tomorrow)
- distance min/max in km
- fitness
- experience
- equipment checkboxes
- transport (car / public transport)
- max travel time (30 / 60 / 90 / 120 min / any)
- a free-text box: "Anything else? e.g. 'hike around Tivoli with a lake view'"

**Results:** one card per option, showing:
- the name, plus the Unverified badge when it applies
- the score and the verdict pill
- the stats row and the weather row
- "Why it fits" and "Watch out"
- the gear as a checklist the user can tick, with a **Print gear list** button (print CSS)
- an OpenStreetMap link

The page also shows `assumptions`, `notes` and the disclaimer. Add a loading state, a clear error state and a small label saying whether the answer came from the AI agent or the stub.

Footer disclaimer: *"High Stakes gives guidance, not guarantees. Conditions change, so check them on the day. In winter mountains, check the Meteomont avalanche bulletin. Emergency: 112."*

**Backend:** `POST /api/plan` takes a `PlanRequest` and returns a `PlanResponse`.
- If `AGENT_MODE=llm`, call `agent_adapter.plan_with_llm(req)` with a 45-second timeout. On any error or timeout, fall back to the stub and add a note.
- The stub ignores the free text and adds a note that understanding free text needs the AI agent.

## Shared contract (highstakes/contract.py)
**Don't change these field names without telling the team.** A teammate is coding against them in parallel.

```python
class PlanRequest(BaseModel):
    free_text: str | None
    activity: Literal["hiking", "city"]
    start: str = "Rome"
    near: str | None
    date: str                      # YYYY-MM-DD
    distance_km_min: float = 0
    distance_km_max: float = 15
    fitness: Literal["low", "medium", "high"]
    experience: Literal["beginner", "intermediate", "experienced", "expert_alpine"]
    equipment: list[str] = []
    transport: Literal["car", "public_transport"] = "car"
    max_travel_minutes: int | None = None
    today: str                     # server date, so the LLM can resolve "tomorrow"

class GearItem(BaseModel):
    item: str
    why: str

class Option(BaseModel):
    trip_id: str
    name: str
    verified: bool
    match_score: int               # 0–100
    verdict: Literal["go", "caution", "not_recommended"]
    why_it_fits: list[str]
    watch_out: list[str]
    stats: dict                    # distance_km, ascent_m, est_hours, difficulty, travel_minutes, travel_mode (null if unknown)
    weather: dict                  # available, label, temp_min_c, temp_max_c, precip_prob_pct, wind_gust_kmh, sunrise, sunset
    gear: dict[str, list[GearItem]]  # keys: essential, recommended, technical
    missing_required: list[str]
    links: list[str]

class PlanResponse(BaseModel):
    summary: str
    request_understood: dict       # activity, start, area, date, distance range, fitness, experience, equipment, transport
    assumptions: list[str]
    options: list[Option]          # 0–3
    notes: list[str]
    questions_for_user: list[str]  # max 2
    disclaimer: str
    generated_by: Literal["llm", "stub"]
```
Use proper nested pydantic models for `stats`, `weather` and `request_understood`. They're shown as dicts here only to keep this prompt short. Export the JSON Schema to `plan_response.schema.json`; the teammate uses it for Gemini structured output.

## Build order
Stop after each phase, run the tests, and show me the exact commands to run it.

1. **Skeleton:** the repo layout, models and contract, the trips.json draft and VERIFY.md, `find_trips` (filters plus distance/difficulty scoring, no weather yet), `get_trip_details`, the MCP server on stdio, and unit tests. Show me how to try it with the MCP Inspector (`npx @modelcontextprotocol/inspector`), and give me the Claude Desktop config.
2. **Weather, scoring, gear:** the Open-Meteo client with caching, full scoring and verdicts, `get_weather`, `assess_trip`, `get_gear_list`, the gear rules, `DEMO_MODE` fixtures, and tests.
3. **Web:** the FastAPI backend, the form, the result cards, the stub planner, the `agent_adapter.py` placeholder, and the streamable HTTP transport for the MCP server.
4. **Polish:** the golden scenario tests and the README. Only if time remains, add the Nominatim/Overpass fallback. It comes last because it's the least reliable part.

## Golden scenarios (tests/test_scenarios.py, run on fixtures)
1. Hike near Tivoli, 0–10 km, tomorrow, medium fitness, beginner, boots and rain jacket → a Tivoli-area hike ranks first, with reasons and gear.
2. Terminillo summit in December with snow in the fixture, beginner, no technical gear → **not_recommended**. The answer explains the snow and ice, `missing_required` lists crampons, ice axe and helmet, and a lower alternative is suggested.
3. The same trip for an expert_alpine person with crampons, ice axe and helmet → **caution** (not go), with the technical gear list and the Meteomont reminder.
4. City trip from Rome by public transport on a rainy-day fixture → trips with a low `outdoor_share` rank higher.
5. An area with no curated trips → an honest note, then either unverified OSM routes or an empty list with suggestions. Never a crash.
6. A date past the forecast range → weather `available: false`, a verdict based on season only, clearly labelled.

## README (the judges read it)
Include these sections:
- a one-line pitch
- the problem: who has it, and why existing tools fall short
- how it works: the diagram and the 5 tools
- the human-in-the-loop design: facts are deterministic, the LLM never upgrades a verdict, and the person decides
- how to run it locally, in 3 commands
- the Claude Desktop config
- data sources and attribution: OpenStreetMap (ODbL) and Open-Meteo (CC BY 4.0)
- limitations: the curated area is Lazio, and times are estimates
- the adoption path:
  - hiking clubs and CAI sections, tourism offices and Pro Loco, outdoor shops, schools
  - any AI assistant can use it through MCP
  - it scales by adding regional trip datasets

## Rules for you
- Keep the code simple and readable: the team must be able to explain every file to the judges. Use type hints and short functions.
- Don't add dependencies beyond the list without asking. No database, auth, Docker or frontend framework.
- If you're unsure of a real-world fact (trail stats, opening hours, transport), mark it unverified instead of guessing.
- Keep the MCP tool names, `Profile` and `PlanResponse` exactly as specified.
- Start with phase 1 now.

## Progress log (keep this updated)

**Phase 1: done.** Differences from the plan above, so later phases stay consistent:
- `highstakes/tools.py` holds the tool logic as plain functions returning dicts. `mcp_server/server.py` and the stub planner both call it.
- `data/places.json` is a small local place index used by `near` and `start` until the Nominatim fallback (phase 4).
- MCP SDK is 2.x: `MCPServer` from `mcp.server.mcpserver`, tools use `@mcp.tool(structured_output=True)` and must be annotated `-> dict[str, Any]`.
- `Profile.equipment` is lenient: unknown items are kept and reported in `notes` instead of raising.
- Phase-1 scoring uses distance (25), effort (25) and travel (10), rescaled to 100. Effort = km + ascent/100 ("flat-km"). A season check (`best_months`) and unverified data both give at least **caution**. Phase 2 adds weather (30) and daylight (10).
- `find_trips` default `radius_km` is 20.

**Phase 2: done.** Differences from the plan:
- Weather uses the standard library (`urllib`), not httpx: one less dependency. Requests ask for the trip's
  `max_elevation_m`, `past_days=3`, 16 forecast days. After a failure the client skips the network for 60 s and
  falls back to a stale cache if there is one.
- `highstakes/sun.py` computes sunrise/sunset offline, so the daylight check works with no forecast.
- `fixtures/weather/` holds SYNTHETIC weather for 9–28 Dec 2026 (made by `scripts/make_synthetic_fixtures.py`),
  labelled "synthetic" in every output. `scripts/record_fixtures.py` replaces them with real recordings.
  Synthetic calendar: 10 Dec snow above 1200 m, 13 Dec mainly clear, 15 Dec rain, 18 Dec thunderstorms.
- `assess_trip` also returns `safer_alternatives` (up to 2, within 60 km) when the verdict is not_recommended,
  and accepts `start`. `get_gear_list` items carry `owned` when they map to an equipment value.
- City trips: rain lowers the weather score by up to 25 × outdoor_share (12 × for 30–59%).
- Tests force `DEMO_MODE=1` (tests/conftest.py); the `live_mode` fixture mocks the network.

**Phase 3: done.** Differences from the plan:
- The web backend uses **Starlette** instead of FastAPI: it already ships with the MCP SDK, so there's nothing
  extra to install. `python web/app.py` serves on port 8080 (the MCP server uses 8000).
- API: `POST /api/plan` (PlanRequest → PlanResponse; the server sets `today`), `GET /api/config`
  (dates, equipment labels, place names, agent/demo mode). Invalid input → 422 with field-level details.
- The stub planner orders options safest-first. When an area only has trips above the person's level, it
  shows them as not_recommended with reasons, next to up to 2 safer alternatives, instead of "nothing found".
- `GearItem` gained an optional `owned` field (additive, doesn't break the agent).
- `find_trips` results now include `verdict_reasons`, and the response includes `hidden_above_experience`.
- Design: results are drawn as CAI trail signposts (white sign, red-white-red tip, walking time "2h 50'");
  the post colour carries the verdict. Fonts: Barlow Condensed + Barlow (Google Fonts, system fallbacks).

**Phase 4: done.**
- README rewritten for the judges (problem, design rule, verdict rules, try-it, adoption, limitations).
- `highstakes/osm.py`: Nominatim geocoding for places not in `places.json` (also used for `start`), and
  Overpass `route=hiking` relations as **leads only** when an area has fewer than 2 curated hikes.
  Deliberate choice: OSM routes get no verdict or gear list (their distance, climb and elevation are often
  missing, and the snow and daylight rules need them). They appear in `find_trips.osm_routes` and in notes.
  Everything fails safe; demo mode never calls the network.
- 75 tests (OpenStreetMap ones mock the network).

**AI agent: done (13 Dec).**
- `web/agent_adapter.py` talks to Gemini over REST (stdlib only): the tools run in-process (same functions as
  the MCP server), thought signatures are sent back as received, max 8 steps, one retry for bad JSON.
- The model answers a slim JSON (`summary`, `understood`, `picks` with `why_it_fits` / `watch_out`, ...).
  Options are rebuilt from `assess_trip` + `get_gear_list`, so verdicts and facts always come from the rules;
  the tools' verdict reasons are always prepended to `watch_out`.
- Turned on automatically by a key in `gemini_key.txt` (or `.txt.txt` from Notepad) or `GEMINI_API_KEY`.
  Model: `GEMINI_MODEL`, default `gemini-3.5-flash`. Backend timeout raised to 60 s.
- Prompt in `web/agent_prompt.md`. `find_trips` results now carry `highlights` so the model can match wishes.
- Tests simulate Gemini and ignore any real key on the machine.

**Hosting fixes (13 Dec, Render).**
- Open-Meteo answers Render's shared IP with HTTP 429. Real forecasts recorded from a normal connection
  (`scripts/record_fixtures.py`, `record_forecast.bat`) go to `fixtures/recorded/` and are the fallback
  after the stale cache; demo mode prefers them over the synthetic `fixtures/weather/`. Tests ignore them.
- Gemini was slow (38 s for one step): thinkingLevel minimal, compact `find_trips` output for the model,
  and the prompt no longer asks for `assess_trip` per pick (the app re-checks picks itself). 50 s per call,
  100 s overall.
- Gemini answered HTTP 503 "high demand" and timed out. The agent now lists the models the key can use
  (`GET /v1beta/models`), tries the preferred model, then up to 2 other Flash models (stable, non-lite,
  newest first) on 503/429/500/404/timeouts, within a 60 s budget; 25 s per request. Bad keys (403) stop at once.
  The answer's notes say which model replied.
- Still overloaded (503 + timeouts on three models). Default is now ONE Gemini call per answer
  (`web/agent_prompt_fast.md`): the request plus the compact list of all trips go in, JSON picks come out
  (`responseMimeType: application/json`). The app then assesses each pick with the rules and weather, as before,
  and puts not_recommended picks last. `AGENT_STYLE=tools` keeps the tool-calling loop. Model order: GEMINI_MODEL if
  set, else the newest stable Flash; two full models, then a lite one (faster, often less busy). 30 s per request.

**Italy-wide catalogue (16 Dec).**
- 100 well-known hikes in all 20 regions added to `data/trips.json` (126 trips in all), up to grade EE, no via
  ferrata or glaciers. Each was checked against published pages: new `check_status` field (`verified` /
  `source_checked` / `draft`), `sources` (links) and `verify_notes` (which number came from where, which are
  estimates). Source-checked trips can reach *go*, with a reason saying they were not walked by the team.
- New trip fields: `region`, `zone` (Alps / North / Centre / South / Islands), `island`, and for treks `days`,
  `stages` (one per day, with the day's end point for its forecast) and `relies_on_huts`.
- 6 multi-day treks (Giro del Monviso, Sentiero del Viandante, Alta Via 1 north, Via degli Dei, Cammino dei
  Briganti, Meraner Höhenweg). Judged one day at a time with that day's weather and a heavier pack; the trek
  gets its worst day's verdict, reasons are prefixed "Day N:", and a hut trek outside hut season is
  not recommended. `find_trips` returns day trips by default; `min_days`/`max_days` select treks.
- Travel from anywhere: rough car estimate from straight-line distance (x1.3 for roads), + 45 min for the
  Strait of Messina, "needs a ferry" for Sardinia and small islands. Over 180 min (or a ferry) means sleeping
  near the start: the daylight plan then starts walking at 08:30.
- Filters: `region` (Italian or English names), zones, and area names found in trip areas ("Dolomites").
  New MCP tool `list_trips` (catalogue by region/zone/area, no weather calls). 71 Italian cities and
  hiking towns added to `places.json`.
- Fixture scripts now cover every weather point (one per trek day). Web form: "How many days?" select,
  check badge, region, day-by-day plan; new example "Hut to hut in the Dolomites". 114 tests.
