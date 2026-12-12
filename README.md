# High Stakes

An MCP server that gives any AI agent reliable tools to plan day trips (hikes and city trips)
around Rome and Lazio: matching trips, weather, an honest verdict and the gear to bring.
Code produces the facts and the safety rules; the AI only explains them; the person decides.

> Status: **Phase 1 done** (trip search + MCP server). Weather, verdict rules, gear lists and the
> web form come in phases 2–3. The full plan is in [BUILD_PROMPT.md](BUILD_PROMPT.md).

## Run it

Needs Python 3.11+.

```bash
git clone https://github.com/MadForPolandPPre/high_stakes
cd high_stakes
python -m venv .venv
# macOS/Linux: source .venv/bin/activate     Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q          # should print "28 passed"
```

Start the MCP server:

```bash
python mcp_server/server.py                       # stdio (Claude Desktop, MCP Inspector)
python mcp_server/server.py --http --port 8000    # HTTP at http://127.0.0.1:8000/mcp (web backend, Gemini agent)
```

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

| Tool | What it does | Status |
|---|---|---|
| `find_trips` | Filters curated trips by area, distance, experience and transport, then ranks them with reasons | ✅ phase 1 (weather in phase 2) |
| `get_trip_details` | Full trip record, difficulty explained, time per fitness level, map link | ✅ phase 1 |
| `get_weather` | Open-Meteo forecast at the trip's elevation | phase 2 |
| `assess_trip` | Verdict (go / caution / not recommended) with reasons, daylight margin | phase 2 |
| `get_gear_list` | Gear by season, weather, elevation and experience | phase 2 |

## Project layout

```
highstakes/        core logic (no MCP or web code): models, contract, trips, places, scoring, tools
mcp_server/        the MCP server: thin wrappers over highstakes/tools.py
data/              trips.json (curated trips), places.json, VERIFY.md (data checklist)
tests/             unit tests + an end-to-end test over stdio
plan_response.schema.json   response format shared with the Gemini agent (python -m highstakes.contract)
```

## Trip data

All 25 trips in `data/trips.json` are AI-drafted and marked `"verified": false`: their numbers must be
checked by a person before the demo. See [data/VERIFY.md](data/VERIFY.md). Unverified trips are shown
with a warning and can never get better than a **caution** verdict.

Map data © OpenStreetMap contributors (ODbL).
