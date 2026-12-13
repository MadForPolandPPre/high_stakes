"""The Gemini agent, with Gemini simulated: tool loop, thought signatures, and the rule
that verdicts and facts always come from the tools, never from the model."""

import json

import pytest

from highstakes.contract import PlanRequest
from web import agent_adapter
from web.agent_adapter import AgentError, plan_sync

REQ = PlanRequest(activity="hiking", date="2026-12-13", today="2026-12-12",
                  free_text="An easy hike near Tivoli with nice views, to take my girlfriend tomorrow")


def call_part(name, args, signature="sig-1"):
    return {"candidates": [{"content": {"role": "model", "parts": [
        {"functionCall": {"name": name, "args": args}, "thoughtSignature": signature}]}}]}


def text_part(obj):
    text = obj if isinstance(obj, str) else json.dumps(obj)
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


ANSWER = {
    "summary": "Monte Catillo is a lovely, easy walk with views over Tivoli.",
    "understood": {"activity": "hiking", "near": "Tivoli", "date": "2026-12-13", "distance_km_min": 0,
                   "distance_km_max": 8, "fitness": "medium", "experience": "beginner",
                   "equipment": [], "transport": "car"},
    "assumptions": ["Leaving from Rome by car"],
    "picks": [
        {"trip_id": "tivoli-monte-catillo", "why_it_fits": ["Views over Tivoli, as you wanted"],
         "watch_out": [], "verdict": "go"},
        {"trip_id": "made-up-trail", "why_it_fits": ["Invented"]},
    ],
    "questions_for_user": [],
    "notes": [],
}


class FakeGemini:
    def __init__(self, replies):
        self.replies = list(replies)
        self.payloads = []

    def __call__(self, url, payload, key):
        assert key == "test-key" and "generateContent" in url
        self.payloads.append(json.loads(json.dumps(payload)))
        return self.replies.pop(0)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")


def test_tool_loop_builds_answer_from_the_tools(key):
    fake = FakeGemini([
        call_part("find_trips", {"activity": "hiking", "date": "2026-12-13", "near": "Tivoli",
                                 "distance_km_max": 8, "profile": {"experience": "beginner"}}),
        call_part("assess_trip", {"trip_id": "tivoli-monte-catillo", "date": "2026-12-13",
                                  "profile": {"experience": "beginner"}}, signature="sig-2"),
        text_part(ANSWER),
    ])
    resp = plan_sync(REQ, post=fake, style="tools")
    assert resp.generated_by == "llm"
    assert [o.trip_id for o in resp.options] == ["tivoli-monte-catillo"]
    assert any("made-up-trail" in n for n in resp.notes)
    opt = resp.options[0]
    assert opt.why_it_fits == ["Views over Tivoli, as you wanted"]
    assert opt.stats.distance_km == 7.5 and opt.gear.essential and opt.weather.available
    assert resp.request_understood.distance_km_max == 8

    # The tool results went back to Gemini, with its thought signatures kept.
    second = fake.payloads[1]["contents"]
    assert second[1]["parts"][0]["thoughtSignature"] == "sig-1"
    result = second[2]["parts"][0]["functionResponse"]["response"]["result"]
    assert result["trips"][0]["trip_id"] == "tivoli-monte-catillo"
    assert "highlights" in result["trips"][0]
    assert fake.payloads[0]["systemInstruction"]["parts"][0]["text"].startswith("You are High Stakes")


def test_model_cannot_upgrade_a_verdict(key):
    answer = {**ANSWER, "summary": "Go for Terminillo!",
              "picks": [{"trip_id": "terminillo-summit", "why_it_fits": ["Great views"], "verdict": "go"}]}
    resp = plan_sync(REQ.model_copy(update={"experience": "beginner"}), post=FakeGemini([text_part(answer)]))
    opt = resp.options[0]
    assert opt.verdict == "not_recommended"
    assert set(opt.missing_required) == {"Crampons", "Ice axe", "Helmet"}
    assert any("snow" in w.lower() for w in opt.watch_out)  # official reasons always shown


def test_bad_json_is_retried_once_then_gives_up(key):
    ok = plan_sync(REQ, post=FakeGemini([text_part("Sure! Here you go"), text_part(ANSWER)]), style="tools")
    assert ok.options
    with pytest.raises(AgentError):
        plan_sync(REQ, post=FakeGemini([text_part("nope"), text_part("still nope")]), style="tools")


def test_unknown_tool_and_bad_args_are_reported_to_the_model():
    assert "error" in agent_adapter.run_tool("delete_everything", {})
    assert "error" in agent_adapter.run_tool("find_trips", {"colour": "blue"})


def test_invalid_understood_fields_fall_back_to_the_form(key):
    answer = {**ANSWER, "understood": {"date": "next Saturday", "fitness": "superhuman", "distance_km_max": 6}}
    resp = plan_sync(REQ, post=FakeGemini([text_part(answer)]))
    assert resp.request_understood.date == "2026-12-13"
    assert resp.request_understood.fitness == "medium"
    assert resp.request_understood.distance_km_max == 6


def test_no_key_means_fallback(monkeypatch):
    with pytest.raises(AgentError, match="No Gemini API key"):
        plan_sync(REQ, post=FakeGemini([]))


def test_key_file_from_notepad(monkeypatch, tmp_path):
    f = tmp_path / "gemini_key.txt.txt"
    f.write_text("﻿ABC123\n", encoding="utf-8")
    monkeypatch.setattr(agent_adapter, "KEY_FILES", [tmp_path / "gemini_key.txt", f])
    assert agent_adapter.api_key() == "ABC123"


def test_http_errors_become_agent_errors(monkeypatch):
    import io
    import urllib.error

    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {},
                                     io.BytesIO(b'{"error": {"message": "API key not valid"}}'))
    monkeypatch.setattr(agent_adapter.urllib.request, "urlopen", refuse)
    with pytest.raises(AgentError, match="403.*API key not valid"):
        agent_adapter._http_post("https://example.invalid", {}, "k")


def test_app_switches_to_the_agent_when_a_key_exists(monkeypatch):
    from web.app import agent_mode
    assert agent_mode() == "stub"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert agent_mode() == "llm"
    monkeypatch.setenv("AGENT_MODE", "stub")
    assert agent_mode() == "stub"


def test_retries_without_thinking_setting_if_the_model_refuses_it(key):
    calls = []

    def post(url, payload, k):
        calls.append("generationConfig" in payload)
        if len(calls) == 1:
            raise AgentError("Gemini answered HTTP 400: thinking_level is not supported for this model")
        return text_part(ANSWER)
    resp = plan_sync(REQ, post=post, style="tools")
    assert resp.options and calls == [True, False]


MODEL_LIST = {"models": [
    {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.7-flash", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    {"name": "models/gemini-3.7-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash-preview", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.7-flash-tts", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]},
]}


def test_candidate_models_prefers_configured_then_newest_stable_flash(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    models = agent_adapter.candidate_models("k", get=lambda url, key: MODEL_LIST)
    assert models == ["gemini-3.5-flash", "gemini-3.7-flash", "gemini-3.7-flash-lite", "gemini-3.8-flash-preview"]


def test_without_a_setting_the_newest_stable_flash_goes_first():
    models = agent_adapter.candidate_models("k", get=lambda url, key: MODEL_LIST)
    assert models == ["gemini-3.7-flash", "gemini-3.5-flash", "gemini-3.7-flash-lite", "gemini-3.8-flash-preview"]


def test_busy_model_falls_over_to_the_next_one(key, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    used = []

    def post(url, payload, k):
        model = url.split("/models/")[1].split(":")[0]
        used.append(model)
        if model == "gemini-3.5-flash":
            raise AgentError("Gemini answered HTTP 503: This model is currently experiencing high demand.")
        return text_part(ANSWER)
    resp = plan_sync(REQ, post=post, get=lambda url, k: MODEL_LIST)
    assert used == ["gemini-3.5-flash", "gemini-3.7-flash"]
    assert resp.generated_by == "llm" and "AI model: gemini-3.7-flash" in resp.notes


def test_bad_key_does_not_try_other_models(key):
    used = []

    def post(url, payload, k):
        used.append(url)
        raise AgentError("Gemini answered HTTP 403: API key not valid")
    with pytest.raises(AgentError, match="403"):
        plan_sync(REQ, post=post, get=lambda url, k: MODEL_LIST)
    assert len(used) == 1


def test_one_call_mode_sends_the_trip_list_and_checks_the_picks(key):
    fake = FakeGemini([text_part({**ANSWER, "picks": [
        {"trip_id": "terminillo-summit", "why_it_fits": ["Big views"]},
        {"trip_id": "tivoli-monte-catillo", "why_it_fits": ["Views over Tivoli"]}]})])
    resp = plan_sync(REQ.model_copy(update={"experience": "beginner"}), post=fake)
    sent = fake.payloads[0]
    assert len(fake.payloads) == 1 and "tools" not in sent
    assert sent["generationConfig"]["responseMimeType"] == "application/json"
    assert "terminillo-summit" in sent["contents"][0]["parts"][0]["text"]  # the whole list goes in
    assert [o.trip_id for o in resp.options] == ["tivoli-monte-catillo", "terminillo-summit"]  # unsafe last
    assert resp.options[1].verdict == "not_recommended"


def test_one_call_mode_bad_json_is_an_error(key):
    with pytest.raises(AgentError, match="valid JSON"):
        plan_sync(REQ, post=FakeGemini([text_part("not json at all")]))
