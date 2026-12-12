# High Stakes

An MCP server that gives any AI agent reliable tools to plan day trips (hikes and city trips)
around Rome and Lazio: matching trips, weather, an honest verdict and the gear to bring.
Code produces the facts and the safety rules; the AI only explains them; the person decides.

> Status: **Phase 3 done**: 5 MCP tools + a no-login web form. The full plan is in
> [BUILD_PROMPT.md](BUILD_PROMPT.md).

## Run it

Needs Python 3.11+.

```bash
git clone https://github.com/MadForPolandPPre/high_stakes
cd high_stakes
python -m venv .venv
# macOS/Linux: source .venv/bin/activate     Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q          # should print "62 passed"
```

Open the web form:

```bash
python web/app.py                 # then open http://127.0.0.1:8080
DEMO_MODE=1 python web/app.py     # demo weather, works offline
# Windows PowerShell: $env:DEMO_MODE="1"; python web/app.py
```

Answers come from the rule-based planner (no AI). With `AGENT_MODE=llm` the form asks the AI agent
(`web/agent_adapter.py`, see [AGENT_SYSTEM_PROMPT.md](AGENT_SYSTEM_PROMPT.md)) and falls back to the
rule-based planner automatically if the agent fails or takes more than 45 s.

Start the MCP server (for Claude Desktop or the AI agent):

```bash
python mcp_server/server.py                       # stdio (Claude Desktop, MCP Inspector)
python mcp_server/server.py --http --port 8000    # HTTP at http://127.0.0.1:8000/mcp (web backend, Gemini agent)
```

### Demo mode (no internet needed)

```bash
python scripts/record_fixtures.py     # on demo morning, with internet: saves real forecasts
DEMO_MODE=1 python mcp_server/server.py
# Windows PowerShell: $env:DEMO_MODE="1"; python mcp_server/server.py
```

Without recordings, `fixtures/weather/` holds **synthetic** weather (9–28 Dec 2026) used by the tests;
the tools label it "synthetic" so it can't be mistaken for a forecast.

### Try the tools in a browser (MCP Inspector, needs Node.js)

```bash
npx @modelcontextprotocol/inspector python mcp_server/server.py
```

Open the link it prints → **Connect** → **Tools** → `find_trips`. Example arguments:

```json
{"activity": "hiking", "date": "2026-12-13", "near": "Tivoli", "distance_km_max": 10,
 "profile": {"fitness": "medium", "experience": "beginner", "equipment": ["hiking_boots"]}}
```

### Use it from Claude Desktop

Settings → Developer → Edit Config, then add (use your own absolute paths; on Windows use the
`.venv\\Scripts\\python.exe` path and double backslashes):

```json
{
  "mcpServers": {
    "high-stakes": {
      "command": "/ABSOLUTE/PATH/high_stakes/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/high_stakes/mcp_server/server.py"]
    }
  }
}
```

Restart Claude Desktop and ask: *"Find me an easy hike near Tivoli for tomorrow, under 10 km."*

## Tools

| Tool | What it does |
|---|---|
| `find_trips` | Filters curated trips by area, distance, experience and transport; ranks them with weather, daylight and reasons |
| `get_trip_details` | Full trip record, difficulty explained, time per fitness level, map link |
| `get_weather` | Open-Meteo forecast at any place and elevation (snow depth, freezing level, gusts, sunset) |
| `assess_trip` | Verdict (go / caution / not recommended) with reasons, score breakdown, daylight plan, safer alternatives |
| `get_gear_list` | Essential / recommended / technical gear from season, weather, elevation, duration and owned equipment |

### How verdicts work (deterministic, in `highstakes/scoring.py`)
- **not recommended**: grade above your experience; thunderstorms on an exposed route; gusts ≥ 80 km/h above 1000 m;
  snow or ice on steep terrain without crampons, ice axe and helmet or without expert experience; finishing after sunset.
- **caution**: rain ≥ 60%; gusts ≥ 50 km/h above 1000 m; ≥ 32 °C; any snow on the route; < 1 h of daylight to spare;
  outside the usual season; no forecast; unverified trip data.
- **go**: everything else. The AI may explain a verdict but never upgrade it.

## Project layout

```
highstakes/        core logic (no MCP or web code): models, contract, trips, places, weather, sun,
                   scoring, gear, tools
mcp_server/        the MCP server: thin wrappers over highstakes/tools.py
web/               the web form (Starlette): app.py, stub_planner.py (rules, no AI),
                   agent_adapter.py (AI agent placeholder), static/ (HTML, CSS, JS)
data/              trips.json (curated trips), places.json, gear_rules.json, VERIFY.md (data checklist)
fixtures/weather/  recorded or synthetic Open-Meteo responses for DEMO_MODE and tests
scripts/           record_fixtures.py (real forecasts), make_synthetic_fixtures.py
tests/             unit tests + an end-to-end test over stdio
plan_response.schema.json   response format shared with the Gemini agent (python -m highstakes.contract)
```

## Trip data

All 25 trips in `data/trips.json` are AI-drafted and marked `"verified": false`: their numbers must be
checked by a person before the demo. See [data/VERIFY.md](data/VERIFY.md). Unverified trips are shown
with a warning and can never get better than a **caution** verdict.

Map data © OpenStreetMap contributors (ODbL). Weather data by Open-Meteo.com (CC BY 4.0).
