"""Web app: the rule-based planner and the HTTP API (called in-process, no network)."""

import json

import anyio
import pytest

from highstakes.contract import PlanRequest, PlanResponse
from web import stub_planner
from web.app import app


def _req(**kw):
    base = {"activity": "hiking", "date": "2026-12-13", "today": "2026-12-12"}
    return PlanRequest(**{**base, **kw})


def test_stub_plan_for_tivoli():
    resp = stub_planner.plan(_req(near="Tivoli", distance_km_max=10, experience="beginner",
                                  equipment=["hiking_boots"]))
    assert resp.generated_by == "stub"
    assert resp.options[0].trip_id == "tivoli-monte-catillo"
    assert len(resp.options) <= 3
    opt = resp.options[0]
    assert opt.weather.available and opt.weather.sunset
    assert opt.gear.essential
    boots = next(g for g in opt.gear.essential if g.item == "Hiking shoes or boots")
    assert boots.owned is True
    assert opt.weather.label not in " ".join(opt.why_it_fits + opt.watch_out)  # weather not repeated


def test_stub_explains_trips_above_your_level():
    resp = stub_planner.plan(_req(near="Terminillo", distance_km_max=12, experience="beginner"))
    assert resp.summary.startswith("Monte Terminillo")
    terminillo = next(o for o in resp.options if o.trip_id == "terminillo-summit")
    assert terminillo.verdict == "not_recommended"
    assert set(terminillo.missing_required) == {"Crampons", "Ice axe", "Helmet"}
    safer = [o for o in resp.options if o.trip_id != "terminillo-summit"]
    assert safer and all(o.verdict != "not_recommended" for o in safer)
    assert resp.options[-1].trip_id == "terminillo-summit"  # safest first


def test_stub_mentions_free_text_and_handles_no_results():
    resp = stub_planner.plan(_req(near="Florence", free_text="with my dog"))
    assert resp.options == []
    assert any("free text" in n for n in resp.notes)
    assert resp.questions_for_user


async def _call(method: str, path: str, body=None):
    raw = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
             "root_path": "", "headers": [(b"content-type", b"application/json"), (b"host", b"test")],
             "client": ("127.0.0.1", 1), "server": ("test", 80)}
    sent, messages = False, []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    data = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, data


def call(method, path, body=None):
    return anyio.run(_call, method, path, body)


def test_api_plan_returns_the_contract():
    status, data = call("POST", "/api/plan", {"activity": "city", "date": "2026-12-15",
                                              "transport": "public_transport", "distance_km_max": 8})
    assert status == 200
    resp = PlanResponse.model_validate_json(data)
    assert resp.options and resp.generated_by == "stub"


def test_api_rejects_bad_input_with_clear_errors():
    status, data = call("POST", "/api/plan", {"activity": "skiing"})
    assert status == 422
    body = json.loads(data)
    assert any(d.startswith("activity") for d in body["details"])
    assert any(d.startswith("date") for d in body["details"])
    status, _ = call("POST", "/api/plan", b"not json")
    assert status == 400


def test_api_config_and_index():
    status, data = call("GET", "/api/config")
    cfg = json.loads(data)
    assert status == 200 and "Tivoli" in cfg["places"] and cfg["demo_mode"] is True
    assert {e["value"] for e in cfg["equipment"]} >= {"crampons", "ice_axe", "helmet"}
    status, data = call("GET", "/")
    assert status == 200 and b"High Stakes" in data


def test_llm_mode_falls_back_to_rules_when_agent_fails(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "llm")
    status, data = call("POST", "/api/plan", {"activity": "hiking", "date": "2026-12-13", "near": "Tivoli"})
    resp = PlanResponse.model_validate_json(data)
    assert status == 200 and resp.generated_by == "stub"
    assert "didn't answer" in resp.notes[0]


def test_llm_mode_uses_agent_answer(monkeypatch):
    from web import agent_adapter
    canned = stub_planner.plan(_req(near="Tivoli")).model_copy(update={"generated_by": "llm",
                                                                        "summary": "From the agent."})

    async def fake(req):
        return canned
    monkeypatch.setenv("AGENT_MODE", "llm")
    monkeypatch.setattr(agent_adapter, "plan_with_llm", fake)
    status, data = call("POST", "/api/plan", {"activity": "hiking", "date": "2026-12-13", "near": "Tivoli"})
    resp = PlanResponse.model_validate_json(data)
    assert resp.generated_by == "llm" and resp.summary == "From the agent."


def test_prefer_ipv4_sorts_ipv4_first(monkeypatch):
    import socket
    from highstakes import net
    fake = [(socket.AF_INET6, 1, 6, "", ("::1", 443, 0, 0)), (socket.AF_INET, 1, 6, "", ("1.2.3.4", 443))]
    monkeypatch.setattr(net, "_original_getaddrinfo", lambda *a, **k: fake)
    assert net._ipv4_first("example.com", 443)[0][0] == socket.AF_INET
