"""High Stakes web app: the no-login form and its JSON API.

Run it:
    python web/app.py                 # http://127.0.0.1:8080
    DEMO_MODE=1 python web/app.py     # recorded weather, works offline
    AGENT_MODE=llm python web/app.py  # use the AI agent (falls back to rules if it fails)

Built on Starlette, which already comes with the MCP SDK: nothing extra to install.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, JSONResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402
from starlette.staticfiles import StaticFiles  # noqa: E402

from highstakes import places  # noqa: E402
from highstakes.contract import PlanRequest, PlanResponse  # noqa: E402
from highstakes.models import EQUIPMENT  # noqa: E402
from highstakes.weather import demo_mode, rome_today  # noqa: E402
from web import agent_adapter, stub_planner  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
AGENT_TIMEOUT_S = 45

EQUIPMENT_LABELS = {
    "hiking_boots": "Hiking boots", "trekking_poles": "Trekking poles", "rain_jacket": "Rain jacket",
    "warm_layers": "Warm layers", "headlamp": "Headlamp", "microspikes": "Microspikes",
    "crampons": "Crampons", "ice_axe": "Ice axe", "helmet": "Helmet",
}


def agent_mode() -> str:
    return os.environ.get("AGENT_MODE", "stub").strip().lower()


async def make_plan(req: PlanRequest) -> PlanResponse:
    if agent_mode() == "llm":
        try:
            resp = await asyncio.wait_for(agent_adapter.plan_with_llm(req), timeout=AGENT_TIMEOUT_S)
            return PlanResponse.model_validate(resp)
        except Exception as exc:  # timeout, not implemented, bad JSON, network...
            reason = "it took too long" if isinstance(exc, asyncio.TimeoutError) else type(exc).__name__
            fallback = await run_in_threadpool(stub_planner.plan, req)
            fallback.notes.insert(0, f"The AI agent didn't answer ({reason}), so this answer "
                                     "comes from the rule-based planner.")
            return fallback
    return await run_in_threadpool(stub_planner.plan, req)


async def index(request: Request) -> FileResponse:
    return FileResponse(STATIC / "index.html")


async def config(request: Request) -> JSONResponse:
    today = rome_today()
    return JSONResponse({
        "today": today.isoformat(),
        "tomorrow": (today + timedelta(days=1)).isoformat(),
        "equipment": [{"value": e, "label": EQUIPMENT_LABELS.get(e, e)} for e in EQUIPMENT],
        "places": places.known_place_names(),
        "agent_mode": agent_mode(),
        "demo_mode": demo_mode(),
    })


async def plan_endpoint(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return JSONResponse({"error": "Send the form as a JSON object."}, status_code=400)
    body["today"] = rome_today().isoformat()
    try:
        req = PlanRequest.model_validate(body)
    except ValidationError as exc:
        details = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        return JSONResponse({"error": "Some fields are missing or invalid.", "details": details},
                            status_code=422)
    resp = await make_plan(req)
    return JSONResponse(resp.model_dump(mode="json"))


app = Starlette(routes=[
    Route("/", index),
    Route("/api/config", config),
    Route("/api/plan", plan_endpoint, methods=["POST"]),
    Mount("/static", StaticFiles(directory=STATIC), name="static"),
])


def main() -> None:
    import uvicorn
    parser = argparse.ArgumentParser(description="High Stakes web app")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    print(f"High Stakes on http://{args.host}:{args.port}  "
          f"(agent: {agent_mode()}, demo weather: {'on' if demo_mode() else 'off'})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
