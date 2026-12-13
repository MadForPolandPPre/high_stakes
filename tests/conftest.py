import pytest


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch, tmp_path):
    """Tests never touch the network: weather comes from fixtures/weather/, and a real
    Gemini key on the developer's machine is ignored (no AI calls from tests)."""
    from highstakes import weather
    from web import agent_adapter
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setattr(weather, "RECORDED_DIR", tmp_path / "no_recordings")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("AGENT_MODE", raising=False)
    monkeypatch.setattr(agent_adapter, "KEY_FILES", [tmp_path / "no_key.txt"])
    monkeypatch.setattr(agent_adapter, "_models_cache", (0.0, []))

    def no_model_list(url, key):
        raise agent_adapter.AgentError("model list not available in tests")
    monkeypatch.setattr(agent_adapter, "_http_get", no_model_list)


@pytest.fixture
def live_mode(monkeypatch, tmp_path):
    """Non-demo mode with an empty, private cache (network calls must be mocked)."""
    from highstakes import weather
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.setattr(weather, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(weather, "_last_failure", 0.0)
    weather._memory_cache.clear()
    yield weather
    weather._memory_cache.clear()
