# High Stakes

**Hiking tools for AI agents that check the weather, the daylight and your experience before
suggesting a hike, and say "not today" when they should.**

High Stakes is an MCP server plus a no-login web form for planning hikes across Italy (the Alps, the
Apennines, the south and the islands) and city trips around Rome. You describe your day ("easy hike near
Tivoli, under 10 km, tomorrow, beginner", or "hut to hut in the Dolomites for a week"); it answers with up
to three options, each with that day's weather at the summit, the time you'd be back versus sunset, an
honest verdict (**go / caution / not recommended**) and a gear list made for you.

The catalogue has **126 trips in all 20 regions**: 100 of Italy's best-known hikes, each checked
against a published route page (linked in the data), including 6 multi-day treks judged day by day, plus 26
hikes and city trips around Rome.

Built for lablab.ai's AGENT STACK 48 hackathon, *Tools & Toolkits for AI Agents* track.

- **Live demo:** https://high-stakes-9y4c.onrender.com (no login; the free server may take up to a minute to wake)
- **Team Vibe_Clauders:** Riccardo Sordi, Batkhuslen Bat-Erdene

---

## The problem

Most bad days in the hills around Rome start with a reasonable-sounding plan that nobody checked
against the actual conditions: setting off too late on a short December day, finding snow and ice
at 2,000 m with trainers on, or picking a trail that's beyond your experience.

The tools people use today each cover one piece:

- **Route apps** (Komoot, AllTrails, Wikiloc) show *where* to go, not whether *you* should go *on that day*.
- **Weather apps** forecast the town at the bottom, not the ridge at the top.
- **General AI chatbots** answer confidently and can invent trails, distances and conditions.

Nobody puts the trail, the forecast at altitude, the daylight, your fitness, your experience and your
gear into one decision, and explains it.

## What High Stakes does

| You say | High Stakes answers |
|---|---|
| Easy hike near Tivoli, 0–10 km, tomorrow, beginner, I have boots | **Monte Catillo loop**: 7.5 km, 450 m climb, about 2 h 50'. Mainly clear, −1 to 8 °C. Back by 11:30, sunset 16:38. Bring 1.5 L of water, a warm layer, hat and gloves. |
| Terminillo summit, first time in snow, December | **Not recommended**: grade EE is above beginner level, and there's snow on steep terrain. *You don't have: crampons, ice axe, helmet.* Here are two safer hikes instead. |
| City trip by train on a rainy day | Orvieto, Bracciano and Anagni first (mostly indoors). Ostia Antica drops down: 90% of that visit is outdoors. |
| Hut to hut in the Dolomites, 4–7 days, from Milan | **Alta Via 1, northern half (5 days)**: judged day by day with each day's forecast; *not recommended* in December, because the huts are closed. Day hikes such as Lago di Braies are offered instead. |
| Cala Luna in Sardinia, from Rome | Travel: *needs a ferry to Sardinia*, so plan to sleep nearby the night before; the daylight plan then starts at 08:30. |

*Example answers from the demo data (synthetic weather for 13 and 15 December 2026).*

## How it works

```
 Web form (no login) ──► rule-based planner ─┐
                                             ├──► High Stakes core ──► curated trips (data/trips.json)
 Any AI agent ──MCP──► High Stakes MCP server┘      (Python)       ├─► Open-Meteo weather at the summit
 (Claude Desktop, Gemini, ...)                                      ├─► sunrise/sunset (computed offline)
                                                                    ├─► gear rules (data/gear_rules.json)
                                                                    └─► OpenStreetMap (fallback leads)
```

Six MCP tools, usable by any agent:

| Tool | What it does |
|---|---|
| `find_trips` | Filters curated trips by region, area, distance, number of days, experience and transport, then ranks them with weather, daylight and reasons |
| `list_trips` | The catalogue at a glance: every trip in a region, zone (Alps, North, Centre, South, Islands) or area such as the Dolomites, with no weather calls |
| `get_trip_details` | Full trip record, difficulty explained, time for each fitness level (and each day of a trek), map links, the sources it was checked against |
| `get_weather` | Forecast at any place **and elevation**: snow depth, freezing level, gusts, sunrise and sunset |
| `assess_trip` | The verdict with its reasons, a score breakdown, a daylight plan and safer alternatives |
| `get_gear_list` | Essential, recommended and technical gear from season, weather, elevation, duration and what you own |

### The design rule: code decides the facts, the AI explains, the person chooses

- **Every fact comes from data or code.** Scores, verdicts and gear lists are deterministic Python
  (`highstakes/scoring.py`, `highstakes/gear.py`). The AI can explain a verdict but is told never to
  upgrade it, and the web form works without any AI at all.
- **Every number has a reason.** "7.5 km, inside your 0–10 km range". "Back around 11:28 if you leave at
  08:00; sunset 16:38, about 5 h of light to spare".
- **It shows what you *can't* do, and why.** Ask for Terminillo as a beginner and you see it marked
  *not recommended*, with the missing gear, next to safer options. It doesn't just disappear.
- **It says when it doesn't know.** No forecast means "no forecast" and a caution verdict, never a guess.
  Every trip says how it was checked: *walked by our team*, *checked against a published source* (with the
  links) or *draft* (never better than caution). OpenStreetMap routes are shown only as leads, with no
  verdict and no gear list.

### How verdicts are decided

- **Not recommended:**
  - grade above your experience
  - thunderstorms on an exposed route
  - gusts of 80 km/h or more above 1,000 m
  - snow or ice on steep terrain without crampons, ice axe and helmet, or without winter training
  - finishing after sunset
  - a hut-to-hut trek when its huts are closed
- **Caution:**
  - rain chance of 60% or more
  - gusts of 50 km/h or more above 1,000 m
  - 32 °C or hotter
  - any snow on the route
  - less than 1 h of daylight to spare
  - outside the usual season for that trip
  - no forecast available
  - draft trip data (not yet checked against a source)
- **Go:** everything else.

Multi-day treks are judged **one day at a time**, each with the forecast at that day's end point and
highest point, and a heavier pack. The trek gets its worst day's verdict, and the reasons say which day
("Day 3: Rain is likely (85%)"). Long drives are handled too: over 3 hours (or a ferry to Sardinia or a small
island) means sleeping near the start the night before, so the daylight plan starts walking at 08:30.

## Try it

Needs Python 3.11+.

```bash
git clone https://github.com/MadForPolandPPre/high_stakes && cd high_stakes
pip install -r requirements.txt
DEMO_MODE=1 python web/app.py          # then open http://127.0.0.1:8080
```

On Windows you can simply double-click **`start_demo.bat`**: it installs everything the first time
(in a local `.venv` folder) and starts the demo. In PowerShell, run `$env:DEMO_MODE="1"` first, then
`python web/app.py`. Drop `DEMO_MODE=1` to use live forecasts.

**Demo walkthrough:** click the example signposts on the empty page.
1. *Easy hike near Tivoli*: a good match, with its weather, daylight and gear checklist.
2. *Terminillo, first time in snow*: the safety story, with the missing gear and safer alternatives.
3. *City trip by train*: then switch the date to 15 December (a rainy day in the demo data) and watch
   the indoor sights move up.
4. *Hut to hut in the Dolomites*: a 4–7 day search from Milan, with a day-by-day plan for each trek.

### Put it online (Render, free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/MadForPolandPPre/high_stakes)

The repo has a `render.yaml` Blueprint: one free web service with live weather. Render asks for
`GEMINI_API_KEY` when you create it; leave it empty to run the rule-based planner only. Free services
sleep when idle, so the first visit after a while takes about a minute.

### Use it from any AI agent (MCP)

```bash
python mcp_server/server.py                      # stdio: Claude Desktop, MCP Inspector
python mcp_server/server.py --http --port 8000   # streamable HTTP at http://127.0.0.1:8000/mcp
npx @modelcontextprotocol/inspector python mcp_server/server.py   # click through the tools in a browser
```

Claude Desktop: Settings → Developer → Edit Config. On Windows, use `.venv\\Scripts\\python.exe`
and double backslashes.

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

Then ask: *"Find me an easy hike near Tivoli for tomorrow, under 10 km."*

### The AI agent (Gemini): describe your day in your own words

With a Gemini API key, the form gets a **Describe your day** box: *"an easy hike with great views to take
my girlfriend on Saturday"*. Gemini works out what that means (easy, short, views, which day), calls the
High Stakes tools, picks up to 3 trips and explains them in plain words.

1. Get a free key at [Google AI Studio](https://aistudio.google.com/) (*Get API key*).
2. Save it in a file called `gemini_key.txt` in the project folder (it's git-ignored), or set
   `GEMINI_API_KEY`.
3. Start the app as usual. It switches to the AI agent by itself (`AGENT_MODE=stub` forces the rules).

By default the agent asks Google which models your key can use and takes the newest stable Flash model;
if one is overloaded it moves to the next (a lighter "lite" model is tried third). Set `GEMINI_MODEL` to
force one, e.g. `gemini-4-argon` on a paid key. Each answer is a single Gemini call: your words plus the
trip list go in, the picks come out, and the app checks every pick with the rules and the forecast.
(`AGENT_STYLE=tools` switches to the step-by-step tool-calling version.)

The AI only chooses and explains. Verdicts, numbers, weather and gear lists are rebuilt from the tools
in `web/agent_adapter.py`, so the model can't upgrade a verdict or invent a distance, and the official
safety reasons are always shown. If Gemini is slow (over 60 s), down or the key is wrong, the form falls
back to the rule-based planner and says why. The agent's instructions are plain text in
`web/agent_prompt.md`, so the team can tune its tone without touching code.

For other agents, the full system prompt is in [AGENT_SYSTEM_PROMPT.md](AGENT_SYSTEM_PROMPT.md) and the
response format in `plan_response.schema.json`.

### Reliable in a live demo

- **Recorded forecasts.** `python scripts/record_fixtures.py` (on Windows, double-click
  `record_forecast.bat`) saves today's real forecast for every trip (and every day of a trek) in `fixtures/recorded/`. Demo mode
  replays them, so the demo works with no internet, and the hosted site uses them when the live weather
  service refuses (shared cloud servers can hit its rate limit), labelled "recorded forecast (date)".
  Without recordings, demo mode uses the **synthetic** weather in `fixtures/weather/` (9–28 December
  2026), labelled "synthetic" everywhere it appears.
- Weather is cached. If the service is down, High Stakes uses the last forecast or says there isn't one.
  It pauses network calls for a minute after a failure, so answers stay fast.
- Sunrise and sunset are computed offline, so the daylight check never needs the network.
- 114 automated tests, including the golden scenarios above, treks, ferries and regions, a simulated
  Gemini conversation and an end-to-end MCP test over stdio:
  `python -m pytest -q`.

## Path to adoption

- **Hiking clubs and CAI sections** already maintain trail data. A region's trips are one plain JSON
  file that a club can verify and own (`data/VERIFY.md` is the checklist). Clubs can embed the form
  for members and school groups.
- **Tourist offices, Pro Loco and outdoor shops** can embed the form. The gear list is a natural link
  to a shop.
- **Any AI assistant** can use it through MCP with one config entry. That's the main point of the Tools
  track: agents get rule-checked outdoor safety data instead of improvising it.
- **Scaling** means adding trips to the same file. The 100 Italy-wide hikes show the path: each one cites
  the pages it was checked against, so a club can confirm it on the ground and mark it *verified*. The
  OpenStreetMap fallback already finds candidate routes elsewhere, which then go through the same checks.

## Limitations

- 126 trips: 4 walked and verified by our team (Monte Catillo, Terminillo, both Monte Navegna routes);
  100 checked against published route pages (Komoot, Wikiloc, CAI sections, parks, tourist boards), not
  walked by us, so they can reach *go* but say so; 22 drafts around Rome that never get better than *caution*.
  Where sources disagreed or left a number out (a highest point, a trek's daily split) the value is an
  estimate, and `verify_notes` says so.
- Travel times outside Rome are rough car estimates from straight-line distance; ferries to Sardinia and the
  small islands are not timed.
- Walking times use a standard formula ((km / 4 + climb / 500) × a fitness factor), so they're estimates.
- Snow and wind come from a weather model at the summit's elevation. It's not an avalanche bulletin
  (check Meteomont) and doesn't replace local knowledge or a certified guide.
- Public transport times are only known from Rome, for the trips around Rome.

## Data and credits

- Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
- Map and route data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors (ODbL),
  via Nominatim and Overpass.
- Trail difficulty grades follow the CAI scale (T, E, EE, EEA).

## Project layout

```
highstakes/        core logic: models, contract, trips, places, weather, sun, scoring, gear, osm, tools
mcp_server/        the MCP server (6 tools, thin wrappers over highstakes/tools.py)
web/               web form (Starlette): app.py, stub_planner.py (rules, no AI),
                   agent_adapter.py + agent_prompt.md (Gemini agent), static/ (HTML, CSS, JS)
data/              trips.json, places.json, gear_rules.json, VERIFY.md
fixtures/weather/  recorded or synthetic Open-Meteo responses (demo mode, tests)
scripts/           record_fixtures.py, make_synthetic_fixtures.py
tests/             114 tests: data, scoring, weather, gear, OpenStreetMap, web, AI agent, Italy-wide, golden scenarios, MCP
BUILD_PROMPT.md    the build plan and progress log
```
