import pytest


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    """Tests never touch the network: weather comes from fixtures/weather/."""
    monkeypatch.setenv("DEMO_MODE", "1")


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
