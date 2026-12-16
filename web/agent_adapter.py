"""The AI agent: Gemini reads the person's own words and plans with High Stakes' tools.

How it works:
  1. Gemini gets the request (free text + form fields) and the prompt in web/agent_prompt.md.
  2. It calls the High Stakes tools (find_trips, get_trip_details, assess_trip), which run here
     in Python: the same functions the MCP server exposes.
  3. It answers with a small JSON: which trips it picks and why, in its own words.
  4. This code builds the final answer from the TOOLS: verdicts, stats, weather and gear lists
     always come from the rules, never from the model. So the AI can explain, but it can't
     upgrade a verdict or invent a number.

Switch it on with a Gemini API key (free from Google AI Studio):
  - put the key in a file called gemini_key.txt in the project folder (start_demo.bat reads it), or
  - set the environment variable GEMINI_API_KEY.
Optional: GEMINI_MODEL (default below), e.g. gemini-4-argon on a paid key.

Uses only the standard library (urllib): nothing extra to install.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from highstakes import tools
from highstakes.contract import DISCLAIMER, PlanRequest, PlanResponse, RequestUnderstood
from web import stub_planner

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = ""          # empty: the newest stable Flash model the key can use
MAX_STEPS = 6
HTTP_TIMEOUT_S = 40          # per request; a busy model is skipped rather than waited for
MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
MAX_MODELS = 4               # how many models to try when one is busy
MODEL_BUDGET_S = 60          # don't start another model after this many seconds
MODELS_CACHE_S = 3600
PROMPT_PATH = Path(__file__).resolve().parent / "agent_prompt.md"            # tool-calling style
FAST_PROMPT_PATH = Path(__file__).resolve().parent / "agent_prompt_fast.md"  # one-call style (default)
ROOT = Path(__file__).resolve().parents[1]
# Notepad on Windows often saves "gemini_key.txt" as "gemini_key.txt.txt": accept both.
KEY_FILES = [ROOT / "gemini_key.txt", ROOT / "gemini_key.txt.txt"]


class AgentError(RuntimeError):
    """Anything that should make the app fall back to the rule-based planner."""


# ---------- what the model must answer ----------

class Pick(BaseModel):
    trip_id: str
    why_it_fits: list[str] = Field(default_factory=list)
    watch_out: list[str] = Field(default_factory=list)


class AgentAnswer(BaseModel):
    summary: str
    understood: dict = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    picks: list[Pick] = Field(default_factory=list)
    questions_for_user: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# ---------- tools the model can call ----------

_PROFILE = {
    "type": "object",
    "description": "Who is going.",
    "properties": {
        "fitness": {"type": "string", "enum": ["low", "medium", "high"]},
        "experience": {"type": "string", "enum": ["beginner", "intermediate", "experienced", "expert_alpine"]},
        "equipment": {"type": "array", "items": {"type": "string"},
                      "description": "Owned gear: hiking_boots, trekking_poles, rain_jacket, warm_layers, "
                                     "headlamp, microspikes, crampons, ice_axe, helmet"},
        "transport": {"type": "string", "enum": ["car", "public_transport"]},
    },
}

FUNCTION_DECLARATIONS = [
    {
        "name": "find_trips",
        "description": "Find and rank hikes across Italy (day hikes and multi-day hut treks) and day trips "
                       "around Rome, for a person and a date. Returns up to 5 trips with match_score, verdict "
                       "(go/caution/not_recommended), reasons, warnings, stats, highlights, weather, daylight and, "
                       "for treks, a plan for each day. Trips above the person's experience are hidden.",
        "parameters": {
            "type": "object",
            "properties": {
                "activity": {"type": "string", "enum": ["hiking", "city"]},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "profile": _PROFILE,
                "near": {"type": "string", "description": "Town or area to search around (Tivoli, Cortina, "
                         "Dolomites, Cinque Terre), or a region/zone (Sicily, Alps). Omit for all of Italy."},
                "start": {"type": "string", "description": "Italian town they leave from (default Rome)"},
                "distance_km_min": {"type": "number"},
                "distance_km_max": {"type": "number", "description": "Per day for treks"},
                "max_travel_minutes": {"type": "integer"},
                "min_days": {"type": "integer", "description": "1 = day trips (default)"},
                "max_days": {"type": "integer", "description": "1 = day trips (default); e.g. 7 for treks"},
            },
            "required": ["activity", "date"],
        },
    },
    {
        "name": "get_trip_details",
        "description": "Full record of one trip: description, highlights, difficulty explained, transport notes.",
        "parameters": {"type": "object", "properties": {"trip_id": {"type": "string"}}, "required": ["trip_id"]},
    },
    {
        "name": "assess_trip",
        "description": "Verdict for one trip, person and date, with reasons, score breakdown, daylight plan, "
                       "snow on route and safer alternatives. Call it for every trip you pick.",
        "parameters": {
            "type": "object",
            "properties": {
                "trip_id": {"type": "string"},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "profile": _PROFILE,
                "start": {"type": "string"},
            },
            "required": ["trip_id", "date"],
        },
    },
]

TOOL_FUNCTIONS = {
    "find_trips": tools.find_trips,
    "get_trip_details": tools.get_trip_details,
    "assess_trip": tools.assess_trip,
}


def compact_find(result: dict) -> dict:
    """find_trips without the long explanations: fewer tokens, faster answers.
    The full reasons still reach the person, because the app rebuilds each pick from the tools."""
    if "error" in result:
        return result
    trips = []
    for t in result.get("trips", []):
        s, w, d = t.get("stats", {}), t.get("weather_summary") or {}, t.get("daylight") or {}
        trips.append({
            "trip_id": t["trip_id"], "name": t["name"], "area": t.get("area"),
            "highlights": t.get("highlights", []), "verdict": t["verdict"],
            "verdict_reasons": t.get("verdict_reasons", []), "match_score": t["match_score"],
            "distance_km": s.get("distance_km"), "ascent_m": s.get("ascent_m"), "est_hours": s.get("est_hours"),
            "difficulty": s.get("difficulty"), "travel_minutes": s.get("travel_minutes"),
            "weather": w.get("summary"), "sunset": d.get("sunset"), "back_by": d.get("finish_at"),
        })
    return {"trips": trips, "excluded": result.get("excluded", {}),
            "hidden_above_experience": result.get("hidden_above_experience", []),
            "notes": result.get("notes", [])[:4]}


def run_tool(name: str, args: dict) -> dict:
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"Unknown tool {name!r}", "hint": f"Use one of {sorted(TOOL_FUNCTIONS)}"}
    try:
        result = func(**(args or {}))
        return compact_find(result) if name == "find_trips" else result
    except TypeError as exc:
        return {"error": f"Bad arguments for {name}: {exc}"}
    except Exception as exc:  # a tool bug must not crash the conversation
        return {"error": f"{name} failed: {type(exc).__name__}"}


# ---------- talking to Gemini ----------

def api_key() -> str | None:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    for path in KEY_FILES:
        if not key and path.exists():
            key = path.read_text(encoding="utf-8-sig").strip()
    return key or None


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL or "gemini-3.8-flash"


def agent_style() -> str:
    """'fast' (default): one Gemini call with the whole trip list. 'tools': the tool-calling loop."""
    return "tools" if os.environ.get("AGENT_STYLE", "").strip().lower() == "tools" else "fast"


def _http_post(url: str, payload: dict, key: str) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    return _send(req)


def _http_get(url: str, key: str) -> dict:
    return _send(urllib.request.Request(url, headers={"x-goog-api-key": key}))


def _send(req: urllib.request.Request) -> dict:
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            message = ""
        raise AgentError(f"Gemini answered HTTP {exc.code}: {message[:200]}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AgentError(f"Couldn't reach Gemini ({type(exc).__name__})") from exc


def _parse_answer(text: str) -> AgentAnswer:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    return AgentAnswer.model_validate(json.loads(cleaned[start:end + 1]))


_models_cache: tuple[float, list[str]] = (0.0, [])
_SKIP_WORDS = ("tts", "image", "audio", "live", "embedding", "native", "robotics", "computer-use")


def available_models(key: str, get=None) -> list[str]:
    """Models this key can call with generateContent (cached for an hour). [] if unknown."""
    global _models_cache
    if _models_cache[1] and time.time() - _models_cache[0] < MODELS_CACHE_S:
        return _models_cache[1]
    try:
        data = (get or _http_get)(MODELS_URL, key)
    except AgentError as exc:
        _log(f"couldn't list models: {exc}")
        return []
    names = [m.get("name", "").removeprefix("models/") for m in data.get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    _models_cache = (time.time(), names)
    return names


def candidate_models(key: str, get=None) -> list[str]:
    """The preferred model first, then other Flash models this key has: stable before preview,
    full before lite, newest first. When one model is overloaded, the next is tried."""
    preferred = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    names = available_models(key, get)
    if not names:
        return [preferred or model_name()]

    def version(name: str) -> float:
        m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
        return float(m.group(1)) if m else 0.0

    flash = [n for n in names if "flash" in n and not any(w in n for w in _SKIP_WORDS)]
    flash.sort(key=lambda n: ("preview" in n or "exp" in n, "lite" in n, -version(n)))
    full = [n for n in flash if "lite" not in n]
    lite = [n for n in flash if "lite" in n]
    # Two full models, then the lighter ones: lite models are faster and often less busy.
    mixed = full[:2] + lite[:1] + full[2:] + lite[1:]
    order = ([preferred] if preferred in names else []) + [n for n in mixed if n != preferred]
    return order[:MAX_MODELS] or [preferred or model_name()]


def _worth_trying_another(error: AgentError) -> bool:
    text = str(error)
    return any(code in text for code in ("HTTP 503", "HTTP 429", "HTTP 500", "HTTP 404", "TimeoutError",
                                        "didn't finish", "gave no answer"))


def converse(req: PlanRequest, key: str, post=_http_post, model: str | None = None) -> AgentAnswer:
    """Run the tool-calling loop until Gemini returns its JSON answer."""
    model = model or model_name()
    url = GEMINI_URL.format(model=model)
    request_json = req.model_dump(mode="json")
    contents = [{"role": "user", "parts": [{"text": "Plan this request:\n" + json.dumps(request_json, ensure_ascii=False)}]}]
    base = {
        "systemInstruction": {"parts": [{"text": PROMPT_PATH.read_text(encoding="utf-8")}]},
        "tools": [{"functionDeclarations": FUNCTION_DECLARATIONS}],
        # Picking trips doesn't need deep reasoning: low thinking keeps answers fast.
        "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}},
    }
    retried = False
    for step in range(MAX_STEPS):
        started = time.monotonic()
        _log(f"step {step + 1}: asking {model}...")
        try:
            data = post(url, {**base, "contents": contents}, key)
        except AgentError as exc:
            _log(f"step {step + 1}: failed after {time.monotonic() - started:.1f}s: {exc}")
            # Some models don't accept the thinking setting: retry once without it.
            if "generationConfig" in base and "HTTP 400" in str(exc) and "think" in str(exc).lower():
                base.pop("generationConfig")
                data = post(url, {**base, "contents": contents}, key)
            else:
                raise
        _log(f"step {step + 1}: Gemini answered in {time.monotonic() - started:.1f}s")
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no answer")
            raise AgentError(f"Gemini gave no answer ({reason})")
        content = candidates[0].get("content") or {}
        parts = content.get("parts") or []
        # Keep the model's turn exactly as received: Gemini 3/4 need their thought signatures back.
        contents.append({"role": "model", **{k: v for k, v in content.items() if k != "role"}})

        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if calls:
            contents.append({"role": "user", "parts": [
                {"functionResponse": {"name": c.get("name", ""), "response": {"result": run_tool(c.get("name", ""), c.get("args") or {})}}}
                for c in calls
            ]})
            continue

        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        try:
            return _parse_answer(text)
        except (ValueError, ValidationError) as exc:
            if retried:
                raise AgentError(f"Gemini's answer wasn't valid JSON twice ({exc})") from exc
            retried = True
            contents.append({"role": "user", "parts": [{"text":
                f"That wasn't the JSON object I need ({str(exc)[:200]}). Reply with only the JSON object."}]})
    raise AgentError(f"Gemini didn't finish within {MAX_STEPS} steps")


def _log(message: str) -> None:
    print(f"[agent] {message}", file=sys.stderr, flush=True)


def trip_catalogue(start: str = "Rome") -> list[dict]:
    """Every curated trip, compact, for the one-call style, with its distance from `start`."""
    from highstakes import places
    from highstakes.trips import load_trips
    origin = places.resolve_place(start or "Rome") or places.resolve_place("Rome")
    out = []
    for t in load_trips():
        entry = tools._trip_summary(t)
        del entry["best_months"]
        entry["km_from_start"] = round(places.haversine_km(origin.lat, origin.lon, t.lat, t.lon))
        if t.travel_from_rome_min is not None and places.is_rome(start or "Rome"):
            entry["public_transport_from_rome_min"] = t.travel_from_rome_min.public_transport
        out.append(entry)
    return out


def converse_once(req: PlanRequest, key: str, post=_http_post, model: str | None = None) -> AgentAnswer:
    """One Gemini call: request + trip list in, picks out. The app checks the picks afterwards."""
    model = model or model_name()
    url = GEMINI_URL.format(model=model)
    message = ("Request:\n" + json.dumps(req.model_dump(mode="json"), ensure_ascii=False)
               + "\n\nTrips High Stakes knows:\n" + json.dumps(trip_catalogue(req.start), ensure_ascii=False))
    payload = {
        "systemInstruction": {"parts": [{"text": FAST_PROMPT_PATH.read_text(encoding="utf-8")}]},
        "contents": [{"role": "user", "parts": [{"text": message}]}],
        # Low thinking: fast, and supported by Gemini 3.x Flash models ("minimal" isn't, on 3.7/3.8).
        "generationConfig": {"responseMimeType": "application/json",
                             "thinkingConfig": {"thinkingLevel": "low"}},
    }
    started = time.monotonic()
    _log(f"one call: asking {model}...")
    try:
        try:
            data = post(url, payload, key)
        except AgentError as exc:
            if "HTTP 400" in str(exc) and "think" in str(exc).lower():
                _log(f"one call: {model} refused the thinking setting, retrying without it")
                payload["generationConfig"].pop("thinkingConfig")
                data = post(url, payload, key)
            else:
                raise
    except AgentError as exc:
        _log(f"one call: {model} failed after {time.monotonic() - started:.1f}s: {exc}")
        raise
    _log(f"one call: {model} answered in {time.monotonic() - started:.1f}s")
    candidates = data.get("candidates") or []
    if not candidates:
        raise AgentError(f"Gemini gave no answer ({(data.get('promptFeedback') or {}).get('blockReason', 'empty')})")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    try:
        return _parse_answer(text)
    except (ValueError, ValidationError) as exc:
        raise AgentError(f"Gemini's answer wasn't valid JSON ({str(exc)[:120]})") from exc


# ---------- turning the model's picks into the final answer ----------

def _understood(req: PlanRequest, und: dict) -> PlanRequest:
    """The request as the model understood it, falling back to the form for anything invalid."""
    merged = req.model_dump()
    for field in ("activity", "near", "date", "distance_km_min", "distance_km_max", "fitness",
                  "experience", "equipment", "transport", "start", "max_travel_minutes", "min_days", "max_days"):
        if field in und and und[field] not in (None, ""):
            candidate = {**merged, field: und[field]}
            try:
                PlanRequest.model_validate(candidate)
                merged = candidate
            except ValidationError:
                pass
    if tools._parse_date(merged["date"]) is None:
        merged["date"] = req.date
    return PlanRequest.model_validate(merged)


def build_response(req: PlanRequest, ans: AgentAnswer) -> PlanResponse:
    plan_req = _understood(req, ans.understood)
    profile = {"fitness": plan_req.fitness, "experience": plan_req.experience,
               "equipment": plan_req.equipment, "transport": plan_req.transport}
    notes = list(ans.notes)
    options = []
    for pick in ans.picks:
        if len(options) == 3:
            break
        trip = stub_planner._option_from_assessment(pick.trip_id, plan_req, profile)
        if trip is None:
            notes.append(f"The AI suggested an unknown trip ({pick.trip_id}); it was left out.")
            continue
        option = stub_planner._option(trip, plan_req, profile)  # facts, verdict, weather, gear: from the tools
        why = [w for w in pick.why_it_fits if w.strip()][:5] or option.why_it_fits
        watch = stub_planner._dedupe(trip["verdict_reasons"] + [w for w in pick.watch_out if w.strip()])
        options.append(option.model_copy(update={"why_it_fits": why, "watch_out": watch}))
    # Safety first: anything the rules say not to do goes to the end, whatever the model preferred.
    options.sort(key=lambda o: o.verdict == "not_recommended")

    understood = RequestUnderstood(
        activity=plan_req.activity, start=plan_req.start or "Rome", area=plan_req.near, date=plan_req.date,
        distance_km_min=plan_req.distance_km_min, distance_km_max=plan_req.distance_km_max,
        fitness=plan_req.fitness, experience=plan_req.experience, equipment=plan_req.equipment,
        transport=plan_req.transport, min_days=plan_req.min_days, max_days=plan_req.max_days,
    )
    return PlanResponse(
        summary=ans.summary.strip() or "Here are the trips I found.",
        request_understood=understood,
        assumptions=ans.assumptions[:5],
        options=options,
        notes=notes,
        questions_for_user=ans.questions_for_user[:2],
        disclaimer=DISCLAIMER,
        generated_by="llm",
    )


def plan_sync(req: PlanRequest, post=_http_post, get=None, style: str | None = None) -> PlanResponse:
    key = api_key()
    if not key:
        raise AgentError("No Gemini API key: add gemini_key.txt or set GEMINI_API_KEY")
    started = time.monotonic()
    failures = []
    for model in candidate_models(key, get):
        if failures and time.monotonic() - started > MODEL_BUDGET_S:
            break
        try:
            if (style or agent_style()) == "tools":
                answer = converse(req, key, post, model=model)
            else:
                answer = converse_once(req, key, post, model=model)
        except AgentError as exc:
            failures.append(f"{model}: {exc}")
            if not _worth_trying_another(exc):
                raise
            _log(f"{model} is busy or slow, trying the next model")
            continue
        response = build_response(req, answer)
        response.notes.append(f"AI model: {model}")
        return response
    raise AgentError("Every Gemini model tried was busy or slow (" + "; ".join(failures)[:300] + ")")


async def plan_with_llm(req: PlanRequest) -> PlanResponse:
    return await asyncio.to_thread(plan_sync, req)
