from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from sentinelgate.core.config import AppConfig, load_config
from sentinelgate.services import budget as budget_module
from sentinelgate.services.cache import cache_model_key


def test_default_admin_credential_is_empty(monkeypatch):
    monkeypatch.delenv("SENTINELGATE_ADMIN_TOKEN", raising=False)
    assert AppConfig().server.admin_token == ""


def test_invalid_config_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    config = tmp_path / "invalid.yaml"
    config.write_text("server: [", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid SentinelGate configuration"):
        load_config(str(config))


def test_cache_rejects_sensitive_response(test_app):
    _, app = test_app
    messages = [{"role": "user", "content": "Example contact"}]
    response = {"choices": [{"message": {"content": "person@example.test"}}]}
    assert app.state.cache.store(messages, "gpt-4o-mini", response) is False
    assert app.state.cache.lookup(messages, "gpt-4o-mini") is None


def test_cache_allows_numeric_metadata(test_app):
    _, app = test_app
    messages = [{"role": "user", "content": "Example numeric metadata"}]
    response = {
        "created": 1700000000,
        "choices": [{"message": {"content": "Safe response"}}],
    }
    assert app.state.cache.store(messages, "gpt-4o-mini", response) is True
    assert app.state.cache.lookup(messages, "gpt-4o-mini") is not None


def test_cache_rejects_tool_calls_in_later_choices(test_app):
    _, app = test_app
    messages = [{"role": "user", "content": "Example tool request"}]
    response = {
        "choices": [
            {"message": {"content": "Plain text"}},
            {"message": {"tool_calls": [{"id": "call_test"}]}},
        ]
    }
    assert app.state.cache.store(messages, "gpt-4o-mini", response) is False


def test_concurrent_virtual_key_rate_limit(test_app, monkeypatch):
    _, app = test_app
    manager = app.state.virtual_keys
    key = manager.create_key(name="concurrent", rate_limit_rpm=3, rate_limit_tpm=10000)["key"]
    monkeypatch.setattr(budget_module, "time", SimpleNamespace(time=lambda: 1800000000.0))
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: manager.verify_and_rate_limit(key, 1), range(30)))
    assert sum(result[0] for result in results) == 3


def test_cache_namespace_includes_response_parameters():
    base = cache_model_key("gpt-4o-mini", "openai", 2048)
    assert base != cache_model_key("gpt-4o-mini", "openai", 128)
    assert base != cache_model_key("gpt-4o-mini", "anthropic", 2048)
    assert base != cache_model_key(
        "gpt-4o-mini", "openai", 2048, {"response_format": {"type": "json_object"}}
    )
    assert base == cache_model_key(
        "gpt-4o-mini", "openai", 2048, {"messages": [], "model": "gpt-4o-mini"}
    )


def test_negative_token_estimate_is_rejected(test_app):
    _, app = test_app
    manager = app.state.virtual_keys
    key = manager.create_key(name="negative")["key"]
    assert not manager.verify_and_rate_limit(key, -1)[0]
